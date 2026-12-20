import os
from pathlib import Path
import certifi
from dotenv import load_dotenv
import mysql.connector

load_dotenv(Path(__file__).resolve().parent / ".env")

_REQUIRED_ENV_VARS = ("DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME")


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


def get_connection():
    """Return a TiDB Cloud / MySQL connection using environment variables."""
    return mysql.connector.connect(**get_db_config(include_database=True))


def get_restaurants():
    """Fetch all restaurants from Restaurant_Master."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT * FROM Restaurant_Master ORDER BY Restaurant_ID")
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


def add_restaurant(restaurant_name, city, address="", rating=4.2):
    """Insert a new restaurant into Restaurant_Master and return its ID."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO Restaurant_Master (Restaurant_Name, City, Address, Rating)
            VALUES (%s, %s, %s, %s)
            """,
            (restaurant_name, city, address, rating),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        cursor.close()
        conn.close()


def get_menu_by_restaurant(restaurant_id):
    """Fetch menu items for a specific restaurant."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT * FROM Menu_Master WHERE Restaurant_ID = %s ORDER BY Food_ID",
            (restaurant_id,),
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


def register_student(name, email, mob_no, college_name, password):
    """Insert a new student into Student_Master and return Stu_ID."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO Student_Master (Name, Email, Mob_No, College_Name, Password)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (name, email, mob_no, college_name, password),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        cursor.close()
        conn.close()


def get_student_by_email(email):
    """Fetch a student record by email or name for authentication."""
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT Stu_ID, Name, Email, Mob_No, College_Name, Password
            FROM Student_Master
            WHERE LOWER(Email) = %s OR LOWER(Name) = %s
            LIMIT 1
            """,
            (email, email),
        )
        return cursor.fetchone()
    finally:
        cursor.close()
        conn.close()
