import os
from pathlib import Path
from dotenv import load_dotenv
import mysql.connector
from mysql.connector import errorcode
from campus_break import RUNNER_FEE
from db import get_db_config

load_dotenv(Path(__file__).resolve().parent / ".env")

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_server_connection():
    config = get_db_config(include_database=True)
    db_name = config["database"]
    try:
        return mysql.connector.connect(**config)
    except mysql.connector.Error as err:
        if err.errno != errorcode.ER_BAD_DB_ERROR:
            raise
        base_config = get_db_config(include_database=False)
        conn = mysql.connector.connect(**base_config)
        cursor = conn.cursor()
        try:
            safe_db = db_name.replace("`", "``")
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{safe_db}`")
            cursor.execute(f"USE `{safe_db}`")
            conn.commit()
        finally:
            cursor.close()
        return conn


def setup_database(reset=False):
    conn = get_server_connection()
    cursor = conn.cursor()
    try:
        sql_text = SCHEMA_PATH.read_text(encoding="utf-8")
        for stmt in [s.strip() for s in sql_text.split(";") if s.strip()]:
            cursor.execute(stmt)
        conn.commit()

        if reset:
            cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
            for tbl in ("Timetable_Master", "Order_Master", "Menu_Master", "Restaurant_Master", "Student_Master", "College_Master"):
                cursor.execute(f"TRUNCATE TABLE {tbl}")
            cursor.execute("SET FOREIGN_KEY_CHECKS = 1")
            conn.commit()

        # Seed Colleges
        cursor.execute("SELECT COUNT(*) FROM College_Master")
        if cursor.fetchone()[0] == 0:
            cursor.executemany(
                """
                INSERT IGNORE INTO College_Master (College_Name, College_Code, Address, City)
                VALUES (%s, %s, %s, %s)
                """,
                [
                    ("Shiv Nadar University Chennai", "SNUC", "Rajiv Gandhi Salai (OMR), Kalavakkam", "Chennai"),
                    ("Loyola College", "LOYOLA", "Nungambakkam", "Chennai"),
                ],
            )

        # Seed Restaurants
        cursor.execute("SELECT COUNT(*) FROM Restaurant_Master")
        if cursor.fetchone()[0] == 0:
            cursor.executemany(
                """
                INSERT IGNORE INTO Restaurant_Master (Restaurant_Name, Address, City)
                VALUES (%s, %s, %s)
                """,
                [
                    ("OMR Bakehouse & Cafe", "OMR Main Road, Kalavakkam", "Chennai"),
                    ("Main Gate Tiffin Hub", "Near Campus Main Gate, OMR", "Chennai"),
                ],
            )

        # Seed Menu Items
        cursor.execute("SELECT COUNT(*) FROM Menu_Master")
        if cursor.fetchone()[0] == 0:
            cursor.executemany(
                """
                INSERT INTO Menu_Master (Restaurant_ID, Food_Name, Category, Price)
                VALUES (%s, %s, %s, %s)
                """,
                [
                    (1, "Paneer Tikka Sandwich", "Snacks", 130.00),
                    (1, "Cold Brew Coffee", "Beverages", 95.00),
                    (2, "Masala Dosa", "Breakfast & Lunch", 85.00),
                    (2, "Lemon Soda", "Beverages", 40.00),
                ],
            )

        # Seed Students
        cursor.execute("SELECT COUNT(*) FROM Student_Master")
        if cursor.fetchone()[0] == 0:
            cursor.executemany(
                """
                INSERT IGNORE INTO Student_Master (Name, Email, Mob_No, College_Name, Password)
                VALUES (%s, %s, %s, %s, %s)
                """,
                [
                    ("Ananya Sharma", "ananya.s@snuchennai.edu.in", "9840123451", "Shiv Nadar University Chennai", "pw_hash_01"),
                    ("Rohan Verma", "rohan.v@snuchennai.edu.in", "9840123452", "Shiv Nadar University Chennai", "pw_hash_02"),
                    ("Meera Nair", "meera.n@loyolacollege.edu", "9840123453", "Loyola College", "pw_hash_03"),
                ],
            )

        # Seed Sample Order
        cursor.execute("SELECT COUNT(*) FROM Order_Master")
        if cursor.fetchone()[0] == 0:
            food_total = 130.00 * 1
            cursor.execute(
                """
                INSERT INTO Order_Master (
                    Stu_ID, Food_ID, Quantity, Slot_ID, Slot_Label,
                    Drop_Zone, Food_Total, Runner_Fee, Total_Payable, Status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    1,
                    1,
                    1,
                    2,
                    "Lunch Break",
                    "Main Quad",
                    food_total,
                    RUNNER_FEE,
                    food_total + RUNNER_FEE,
                    "Placed",
                ),
            )

        conn.commit()

        # Seed Sample Timetable
        cursor.execute("SELECT COUNT(*) FROM Timetable_Master")
        if cursor.fetchone()[0] == 0:
            cursor.executemany(
                """
                INSERT INTO Timetable_Master (
                    Stu_ID, Day_Of_Week, Subject_Name, Start_Time, End_Time, Location, Entry_Type
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (1, "Monday", "Data Structures", "09:00:00", "10:15:00", "AB-1 Room 204", "Lecture"),
                    (1, "Monday", "Database Systems", "11:00:00", "12:30:00", "AB-2 Lab 3", "Lab"),
                    (1, "Monday", "Lunch Break", "13:00:00", "14:00:00", "Campus", "Free Slot"),
                    (1, "Tuesday", "Lunch Break", "13:00:00", "14:00:00", "Campus", "Free Slot"),
                    (1, "Tuesday", "Evening Break", "17:00:00", "19:00:00", "Campus", "Free Slot"),
                    (1, "Wednesday", "Lunch Break", "13:00:00", "14:00:00", "Campus", "Free Slot"),
                    (1, "Wednesday", "Operating Systems", "14:00:00", "15:30:00", "AB-1 Room 108", "Lecture"),
                    (1, "Thursday", "Lunch Break", "13:00:00", "14:00:00", "Campus", "Free Slot"),
                    (1, "Friday", "Lunch Break", "13:00:00", "14:00:00", "Campus", "Free Slot"),
                    (1, "Saturday", "Lunch Break", "13:00:00", "14:00:00", "Campus", "Free Slot"),
                ],
            )
            conn.commit()

        print(f"Database '{os.environ['DB_NAME']}' schema and sample data are ready!")
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    import sys

    setup_database(reset="--reset" in sys.argv)
