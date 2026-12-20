import os
from pathlib import Path
from dotenv import load_dotenv
import mysql.connector

load_dotenv(Path(__file__).resolve().parent / ".env")

_REQUIRED_ENV_VARS = ("MYSQL_HOST", "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_DATABASE")


def _get_db_config():
    """Read MySQL connection settings from environment variables without hardcoded defaults."""
    missing = [key for key in _REQUIRED_ENV_VARS if os.getenv(key) is None]
    if missing:
        raise RuntimeError(
            f"Missing required environment variables: {', '.join(missing)}. "
            "Configure them in your .env file."
        )
    return {
        "host": os.environ["MYSQL_HOST"],
        "user": os.environ["MYSQL_USER"],
        "password": os.environ["MYSQL_PASSWORD"],
        "database": os.environ["MYSQL_DATABASE"],
    }


def get_connection():
    """Return a MySQL connection using values loaded from the .env file."""
    return mysql.connector.connect(**_get_db_config())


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
