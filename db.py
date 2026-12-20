import os
from pathlib import Path
import threading
import time
import certifi
from dotenv import load_dotenv
import mysql.connector
from mysql.connector import pooling

load_dotenv(Path(__file__).resolve().parent / ".env")

_REQUIRED_ENV_VARS = ("DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME")

_pool = None
_pool_lock = threading.Lock()
_perf_local = threading.local()


class SimpleTTLCache:
    """Thread-safe in-memory TTL cache for rarely changing reference data."""

    def __init__(self, default_ttl=300):
        self._default_ttl = default_ttl
        self._store = {}
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            expires_at, value = entry
            if time.monotonic() >= expires_at:
                del self._store[key]
                return None
            return value

    def set(self, key, value, ttl=None):
        ttl_sec = self._default_ttl if ttl is None else ttl
        with self._lock:
            self._store[key] = (time.monotonic() + ttl_sec, value)

    def invalidate(self, prefix=None):
        with self._lock:
            if prefix is None:
                self._store.clear()
                return
            for k in [k for k in self._store if k.startswith(prefix)]:
                del self._store[k]


reference_cache = SimpleTTLCache(default_ttl=300)


def reset_perf_metrics():
    """Reset per-request timing counters on the current thread."""
    _perf_local.conn_ms = 0.0
    _perf_local.sql_ms = 0.0
    _perf_local.cache_hit = False


def record_perf_metric(conn_ms=0.0, sql_ms=0.0, cache_hit=False):
    """Accumulate timing metrics for the current request thread."""
    _perf_local.conn_ms = getattr(_perf_local, "conn_ms", 0.0) + conn_ms
    _perf_local.sql_ms = getattr(_perf_local, "sql_ms", 0.0) + sql_ms
    if cache_hit:
        _perf_local.cache_hit = True


def get_perf_metrics():
    """Return accumulated timing metrics for the current request thread."""
    return {
        "conn_ms": round(getattr(_perf_local, "conn_ms", 0.0), 1),
        "sql_ms": round(getattr(_perf_local, "sql_ms", 0.0), 1),
        "cache_hit": bool(getattr(_perf_local, "cache_hit", False)),
    }


def get_db_config(include_database=True):
    """Read TiDB Cloud / MySQL connection settings and TLS options from environment variables."""
    missing = [key for key in _REQUIRED_ENV_VARS if os.getenv(key) is None]
    if missing:
        raise RuntimeError(
            f"Missing required environment variables: {', '.join(missing)}. "
            "Configure them in your .env file or hosting environment."
        )

    raw_port = os.getenv("DB_PORT", "4000").strip() or "4000"
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise RuntimeError(f"Invalid DB_PORT value: '{raw_port}'. Must be an integer.") from exc

    host = os.environ["DB_HOST"].strip()
    config = {
        "host": host,
        "port": port,
        "user": os.environ["DB_USER"],
        "password": os.environ["DB_PASSWORD"],
    }
    if include_database:
        config["database"] = os.environ["DB_NAME"]

    ssl_disabled = os.getenv("DB_SSL_DISABLED", "").strip().lower() in ("1", "true", "yes")
    if ssl_disabled:
        config["ssl_disabled"] = True
    else:
        config["ssl_disabled"] = False
        ssl_ca = os.getenv("DB_SSL_CA", "").strip()
        if ssl_ca:
            config["ssl_ca"] = ssl_ca
            config["ssl_verify_cert"] = True
        elif host not in ("localhost", "127.0.0.1"):
            # TiDB Cloud requires TLS with CA verification.
            config["ssl_ca"] = certifi.where()
            config["ssl_verify_cert"] = True

    return config


def _get_pool():
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                pool_size = int(os.getenv("DB_POOL_SIZE", "5"))
                _pool = pooling.MySQLConnectionPool(
                    pool_name="campus_break_pool",
                    pool_size=max(1, min(pool_size, 32)),
                    pool_reset_session=True,
                    **get_db_config(include_database=True),
                )
    return _pool


def get_connection():
    """Borrow a pooled TiDB Cloud / MySQL connection and verify it is alive."""
    t0 = time.perf_counter()
    conn = _get_pool().get_connection()
    try:
        if not conn.is_connected():
            conn.reconnect(attempts=1, delay=0)
    except mysql.connector.Error:
        conn.close()
        conn = mysql.connector.connect(**get_db_config(include_database=True))
    record_perf_metric(conn_ms=(time.perf_counter() - t0) * 1000)
    return conn


def get_restaurants():
    """Fetch all restaurants from Restaurant_Master (cached)."""
    cached = reference_cache.get("restaurants")
    if cached is not None:
        record_perf_metric(cache_hit=True)
        return cached

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        t0 = time.perf_counter()
        cursor.execute(
            """
            SELECT Restaurant_ID, Restaurant_Name, City, Address, Rating
            FROM Restaurant_Master
            ORDER BY Restaurant_ID
            """
        )
        rows = cursor.fetchall()
        record_perf_metric(sql_ms=(time.perf_counter() - t0) * 1000)
        reference_cache.set("restaurants", rows)
        return rows
    finally:
        cursor.close()
        conn.close()


def add_restaurant(restaurant_name, city, address="", rating=4.2):
    """Insert a new restaurant into Restaurant_Master and return its ID."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        t0 = time.perf_counter()
        cursor.execute(
            """
            INSERT INTO Restaurant_Master (Restaurant_Name, City, Address, Rating)
            VALUES (%s, %s, %s, %s)
            """,
            (restaurant_name, city, address, rating),
        )
        conn.commit()
        record_perf_metric(sql_ms=(time.perf_counter() - t0) * 1000)
        reference_cache.invalidate("restaurants")
        reference_cache.invalidate("menu")
        return cursor.lastrowid
    finally:
        cursor.close()
        conn.close()


def get_menu_by_restaurant(restaurant_id):
    """Fetch menu items for a specific restaurant."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        t0 = time.perf_counter()
        cursor.execute(
            """
            SELECT Food_ID, Restaurant_ID, Food_Name, Category, Price
            FROM Menu_Master
            WHERE Restaurant_ID = %s
            ORDER BY Food_ID
            """,
            (restaurant_id,),
        )
        rows = cursor.fetchall()
        record_perf_metric(sql_ms=(time.perf_counter() - t0) * 1000)
        return rows
    finally:
        cursor.close()
        conn.close()


def register_student(name, email, mob_no, college_name, password):
    """Insert a new student into Student_Master and return Stu_ID."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        t0 = time.perf_counter()
        cursor.execute(
            """
            INSERT INTO Student_Master (Name, Email, Mob_No, College_Name, Password)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (name, email, mob_no, college_name, password),
        )
        conn.commit()
        record_perf_metric(sql_ms=(time.perf_counter() - t0) * 1000)
        return cursor.lastrowid
    finally:
        cursor.close()
        conn.close()


def get_student_by_email(email):
    """Fetch a student record by email or name for authentication."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        t0 = time.perf_counter()
        cursor.execute(
            """
            SELECT Stu_ID, Name, Email, Mob_No, College_Name, Password
            FROM Student_Master
            WHERE Email = %s OR LOWER(Name) = %s
            LIMIT 1
            """,
            (email, email),
        )
        row = cursor.fetchone()
        record_perf_metric(sql_ms=(time.perf_counter() - t0) * 1000)
        return row
    finally:
        cursor.close()
        conn.close()
