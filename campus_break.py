from datetime import datetime, time
import hashlib
import hmac
import secrets
import time as perf_time
import mysql.connector
from db import (
    add_restaurant,
    get_connection,
    get_menu_by_restaurant,
    get_restaurants,
    get_student_by_email,
    record_perf_metric,
    reference_cache,
    register_student,
)

BREAK_SLOTS = {
    1: {"label": "Morning Break", "cutoff": time(10, 15), "window": "10:30 AM - 10:50 AM"},
    2: {"label": "Lunch Break", "cutoff": time(12, 45), "window": "1:00 PM - 1:30 PM"},
    3: {"label": "Evening Break", "cutoff": time(16, 15), "window": "4:30 PM - 4:50 PM"},
}

DROP_ZONES = [
    "Main Quad",
    "Library Steps",
    "Hostel Block A",
    "Academic Block B",
]

ORDER_STATUSES = [
    "Placed",
    "Preparing",
    "Picked Up",
    "Delivered",
    "Cancelled",
]

DAYS_OF_WEEK = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
]

ENTRY_TYPES = [
    "Lecture",
    "Lab",
    "Tutorial",
    "Free Slot",
]

RUNNER_FEE = 15.00


def _hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def _verify_password(password, stored_hash):
    if not stored_hash:
        return False
    if stored_hash.startswith("pbkdf2_sha256$"):
        try:
            _, salt, hex_digest = stored_hash.split("$", 2)
        except ValueError:
            return False
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
        return hmac.compare_digest(candidate.hex(), hex_digest)
    return hmac.compare_digest(password, stored_hash)


def get_colleges():
    cached = reference_cache.get("colleges")
    if cached is not None:
        record_perf_metric(cache_hit=True)
        return cached

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        t0 = perf_time.perf_counter()
        cursor.execute(
            "SELECT College_ID, College_Name, College_Code, Address, City FROM College_Master ORDER BY College_ID"
        )
        rows = cursor.fetchall()
        record_perf_metric(sql_ms=(perf_time.perf_counter() - t0) * 1000)
        reference_cache.set("colleges", rows)
        return rows
    finally:
        cursor.close()
        conn.close()


def add_college(college_name, college_code, address, city):
    if not all([college_name.strip(), college_code.strip(), address.strip(), city.strip()]):
        return {"ok": False, "error": "All college fields are required."}

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO College_Master (College_Name, College_Code, Address, City)
            VALUES (%s, %s, %s, %s)
            """,
            (college_name.strip(), college_code.strip().upper(), address.strip(), city.strip()),
        )
        conn.commit()
        reference_cache.invalidate("colleges")
        return {
            "ok": True,
            "College_ID": cursor.lastrowid,
            "message": f"Added college '{college_name.strip()}'.",
        }
    except mysql.connector.IntegrityError:
        return {"ok": False, "error": f"College code '{college_code.strip().upper()}' already exists."}
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}
    finally:
        cursor.close()
        conn.close()


def create_restaurant(restaurant_name, city, address="", rating=4.2):
    if not restaurant_name.strip() or not city.strip():
        return {"ok": False, "error": "Restaurant name and city are required."}
    try:
        rating_val = float(rating)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Rating must be a valid number."}
    if not (0 <= rating_val <= 5):
        return {"ok": False, "error": "Rating must be between 0 and 5."}

    try:
        new_id = add_restaurant(
            restaurant_name.strip(),
            city.strip(),
            address.strip(),
            round(rating_val, 1),
        )
        return {
            "ok": True,
            "Restaurant_ID": new_id,
            "message": f"Added restaurant '{restaurant_name.strip()}'.",
        }
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}


def get_students():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT Stu_ID, Name, Email, Mob_No, College_Name FROM Student_Master ORDER BY Stu_ID")
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


def get_full_menu(restaurant_id=None):
    cache_key = f"menu:{restaurant_id if restaurant_id is not None else 'all'}"
    cached = reference_cache.get(cache_key)
    if cached is not None:
        record_perf_metric(cache_hit=True)
        return cached

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        t0 = perf_time.perf_counter()
        query = """
            SELECT
                m.Food_ID,
                r.Restaurant_ID,
                r.Restaurant_Name,
                r.City,
                m.Food_Name,
                m.Category,
                m.Price
            FROM Menu_Master m
            JOIN Restaurant_Master r ON m.Restaurant_ID = r.Restaurant_ID
        """
        params = ()
        if restaurant_id is not None:
            query += " WHERE r.Restaurant_ID = %s"
            params = (restaurant_id,)
        query += " ORDER BY r.Restaurant_ID, m.Food_ID"
        cursor.execute(query, params)
        rows = cursor.fetchall()
        record_perf_metric(sql_ms=(perf_time.perf_counter() - t0) * 1000)
        reference_cache.set(cache_key, rows)
        return rows
    finally:
        cursor.close()
        conn.close()


def signup_student(name, email, mob_no, college_name, password):
    if not all([name.strip(), email.strip(), mob_no.strip(), college_name.strip(), password.strip()]):
        return {"ok": False, "error": "All fields are required."}
    if len(password) < 4:
        return {"ok": False, "error": "Password must be at least 4 characters."}

    try:
        new_id = register_student(
            name.strip(),
            email.strip().lower(),
            mob_no.strip(),
            college_name.strip(),
            _hash_password(password),
        )
        return {
            "ok": True,
            "Stu_ID": new_id,
            "student": {
                "Stu_ID": new_id,
                "Name": name.strip(),
                "Email": email.strip().lower(),
                "Mob_No": mob_no.strip(),
                "College_Name": college_name.strip(),
            },
            "message": f"Welcome, {name.strip()}! Account created.",
        }
    except mysql.connector.IntegrityError:
        return {"ok": False, "error": f"Email '{email}' is already registered."}
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}


def login_student(email, password):
    if not email.strip() or not password:
        return {"ok": False, "error": "Username/email and password are required."}

    try:
        student = get_student_by_email(email.strip().lower())
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}

    if not student or not _verify_password(password, student.get("Password", "")):
        return {"ok": False, "error": "Invalid username/email or password."}

    return {
        "ok": True,
        "student": {
            "Stu_ID": student["Stu_ID"],
            "Name": student["Name"],
            "Email": student["Email"],
            "Mob_No": student["Mob_No"],
            "College_Name": student["College_Name"],
        },
        "message": f"Welcome back, {student['Name']}!",
    }


def add_menu_item(restaurant_id, food_name, category, price):
    if not food_name.strip() or not category.strip():
        return {"ok": False, "error": "Food name and category are required."}
    try:
        price_val = float(price)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Price must be a valid number."}
    if price_val <= 0:
        return {"ok": False, "error": "Price must be greater than 0."}

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO Menu_Master (Restaurant_ID, Food_Name, Category, Price)
            VALUES (%s, %s, %s, %s)
            """,
            (restaurant_id, food_name.strip(), category.strip(), round(price_val, 2)),
        )
        conn.commit()
        new_food_id = cursor.lastrowid
        reference_cache.invalidate("menu")
        return {"ok": True, "Food_ID": new_food_id, "message": f"Added '{food_name.strip()}' to menu."}
    except mysql.connector.IntegrityError:
        return {"ok": False, "error": f"Restaurant_ID {restaurant_id} does not exist."}
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}
    finally:
        cursor.close()
        conn.close()


def _build_order_preview(cursor, stu_id, food_id, quantity, slot_id, drop_zone):
    t0 = perf_time.perf_counter()
    cursor.execute("SELECT Stu_ID, Name, College_Name FROM Student_Master WHERE Stu_ID = %s", (stu_id,))
    student = cursor.fetchone()

    cursor.execute(
        """
        SELECT m.Food_ID, m.Food_Name, m.Price, r.Restaurant_ID, r.Restaurant_Name
        FROM Menu_Master m
        JOIN Restaurant_Master r ON m.Restaurant_ID = r.Restaurant_ID
        WHERE m.Food_ID = %s
        """,
        (food_id,),
    )
    item = cursor.fetchone()
    record_perf_metric(sql_ms=(perf_time.perf_counter() - t0) * 1000)

    if not student:
        return {"ok": False, "error": f"No student found with Stu_ID {stu_id}"}
    if not item:
        return {"ok": False, "error": f"No food item found with Food_ID {food_id}"}

    unit_price = float(item["Price"])
    food_total = unit_price * quantity
    grand_total = food_total + RUNNER_FEE
    slot = BREAK_SLOTS[slot_id]

    return {
        "ok": True,
        "stu_id": student["Stu_ID"],
        "student": student["Name"],
        "college": student["College_Name"],
        "restaurant_id": item["Restaurant_ID"],
        "restaurant": item["Restaurant_Name"],
        "food_id": item["Food_ID"],
        "item": item["Food_Name"],
        "unit_price": round(unit_price, 2),
        "quantity": quantity,
        "slot_id": slot_id,
        "slot": slot["label"],
        "delivery_window": slot["window"],
        "drop_zone": drop_zone,
        "food_total": round(food_total, 2),
        "runner_earning": RUNNER_FEE,
        "total_payable": round(grand_total, 2),
        "note": "Food picked up from Main Gate by verified student runner",
    }


def _validate_order_inputs(quantity, slot_id, drop_zone):
    try:
        quantity = int(quantity)
        slot_id = int(slot_id)
    except (TypeError, ValueError):
        return None, None, {"ok": False, "error": "Quantity and slot_id must be integers."}
    if quantity <= 0:
        return None, None, {"ok": False, "error": "Quantity must be at least 1."}
    if drop_zone not in DROP_ZONES:
        return None, None, {"ok": False, "error": f"Invalid drop zone. Choose from: {DROP_ZONES}"}
    if slot_id not in BREAK_SLOTS:
        return None, None, {"ok": False, "error": f"Invalid slot_id. Choose from: {list(BREAK_SLOTS.keys())}"}
    return quantity, slot_id, None


def preview_campus_order(stu_id, food_id, quantity, slot_id, drop_zone, current_time=None):
    quantity, slot_id, err = _validate_order_inputs(quantity, slot_id, drop_zone)
    if err:
        return err

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        return _build_order_preview(cursor, stu_id, food_id, quantity, slot_id, drop_zone)
    finally:
        cursor.close()
        conn.close()


def place_campus_order(stu_id, food_id, quantity, slot_id, drop_zone, current_time=None):
    quantity, slot_id, err = _validate_order_inputs(quantity, slot_id, drop_zone)
    if err:
        return err

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        preview = _build_order_preview(cursor, stu_id, food_id, quantity, slot_id, drop_zone)
        if not preview["ok"]:
            return preview

        t0 = perf_time.perf_counter()
        cursor.execute(
            """
            INSERT INTO Order_Master (
                Stu_ID, Food_ID, Quantity, Slot_ID, Slot_Label,
                Drop_Zone, Food_Total, Runner_Fee, Total_Payable, Status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                preview["stu_id"],
                preview["food_id"],
                preview["quantity"],
                preview["slot_id"],
                preview["slot"],
                preview["drop_zone"],
                preview["food_total"],
                preview["runner_earning"],
                preview["total_payable"],
                "Placed",
            ),
        )
        conn.commit()
        record_perf_metric(sql_ms=(perf_time.perf_counter() - t0) * 1000)
        order_id = cursor.lastrowid
        return {
            **preview,
            "Order_ID": order_id,
            "status": "Placed",
            "message": f"Order #{order_id} placed for {preview['slot']} at {preview['drop_zone']}!",
        }
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}
    finally:
        cursor.close()
        conn.close()


def get_orders(stu_id=None):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        query = """
            SELECT
                o.Order_ID,
                o.Stu_ID,
                s.Name AS Student_Name,
                s.College_Name,
                o.Food_ID,
                m.Food_Name,
                r.Restaurant_Name,
                o.Quantity,
                o.Slot_ID,
                o.Slot_Label,
                o.Drop_Zone,
                o.Food_Total,
                o.Runner_Fee,
                o.Total_Payable,
                o.Status,
                o.Created_At
            FROM Order_Master o
            JOIN Student_Master s ON o.Stu_ID = s.Stu_ID
            JOIN Menu_Master m ON o.Food_ID = m.Food_ID
            JOIN Restaurant_Master r ON m.Restaurant_ID = r.Restaurant_ID
        """
        params = ()
        if stu_id is not None:
            query += " WHERE o.Stu_ID = %s"
            params = (stu_id,)
        query += " ORDER BY o.Order_ID DESC"
        t0 = perf_time.perf_counter()
        cursor.execute(query, params)
        rows = cursor.fetchall()
        record_perf_metric(sql_ms=(perf_time.perf_counter() - t0) * 1000)
        return rows
    finally:
        cursor.close()
        conn.close()


def update_order_status(order_id, status):
    if status not in ORDER_STATUSES:
        return {"ok": False, "error": f"Invalid status. Choose from: {ORDER_STATUSES}"}

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "UPDATE Order_Master SET Status = %s WHERE Order_ID = %s",
            (status, order_id),
        )
        conn.commit()
        if cursor.rowcount == 0:
            return {"ok": False, "error": f"No order found with Order_ID {order_id}"}
        return {"ok": True, "Order_ID": order_id, "status": status, "message": f"Order #{order_id} updated to {status}."}
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}
    finally:
        cursor.close()
        conn.close()


def _parse_hhmm(raw_value):
    try:
        return datetime.strptime(str(raw_value).strip(), "%H:%M").time()
    except ValueError:
        return None


def get_timetable(stu_id=None):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        query = """
            SELECT
                t.Entry_ID,
                t.Stu_ID,
                s.Name AS Student_Name,
                t.Day_Of_Week,
                t.Subject_Name,
                TIME_FORMAT(t.Start_Time, '%H:%i') AS Start_Time,
                TIME_FORMAT(t.End_Time, '%H:%i') AS End_Time,
                t.Location,
                t.Entry_Type
            FROM Timetable_Master t
            JOIN Student_Master s ON t.Stu_ID = s.Stu_ID
        """
        params = ()
        if stu_id is not None:
            query += " WHERE t.Stu_ID = %s"
            params = (stu_id,)
        query += """
            ORDER BY
                FIELD(t.Day_Of_Week, 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'),
                t.Start_Time,
                t.Entry_ID
        """
        t0 = perf_time.perf_counter()
        cursor.execute(query, params)
        rows = cursor.fetchall()
        record_perf_metric(sql_ms=(perf_time.perf_counter() - t0) * 1000)
        return rows
    finally:
        cursor.close()
        conn.close()


def add_timetable_entry(stu_id, day_of_week, subject_name, start_time, end_time, location="", entry_type="Lecture"):
    if day_of_week not in DAYS_OF_WEEK:
        return {"ok": False, "error": f"Invalid day. Choose from: {DAYS_OF_WEEK}"}
    if entry_type not in ENTRY_TYPES:
        return {"ok": False, "error": f"Invalid entry type. Choose from: {ENTRY_TYPES}"}
    if not subject_name.strip():
        return {"ok": False, "error": "Subject or activity name is required."}

    start_t = _parse_hhmm(start_time)
    end_t = _parse_hhmm(end_time)
    if not start_t or not end_t:
        return {"ok": False, "error": "Start and end times must be in HH:MM format."}
    if start_t >= end_t:
        return {"ok": False, "error": "End time must be after start time."}

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO Timetable_Master (
                Stu_ID, Day_Of_Week, Subject_Name, Start_Time, End_Time, Location, Entry_Type
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                stu_id,
                day_of_week,
                subject_name.strip(),
                start_t.strftime("%H:%M:%S"),
                end_t.strftime("%H:%M:%S"),
                location.strip(),
                entry_type,
            ),
        )
        conn.commit()
        return {
            "ok": True,
            "Entry_ID": cursor.lastrowid,
            "message": f"Added '{subject_name.strip()}' on {day_of_week}.",
        }
    except mysql.connector.IntegrityError:
        return {"ok": False, "error": f"No student found with Stu_ID {stu_id}."}
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}
    finally:
        cursor.close()
        conn.close()


def add_timetable_entries_bulk(stu_id, entries):
    """Insert multiple validated timetable entries in a single batch transaction."""
    rows = []
    errors = []
    for item in entries:
        day_of_week = item.get("day_of_week", "")
        entry_type = item.get("entry_type", "Lecture")
        subject_name = item.get("subject_name", "")
        location = item.get("location", "")
        start_t = _parse_hhmm(item.get("start_time", ""))
        end_t = _parse_hhmm(item.get("end_time", ""))

        if day_of_week not in DAYS_OF_WEEK:
            errors.append(f"Invalid day: {day_of_week}")
            continue
        if entry_type not in ENTRY_TYPES:
            errors.append(f"Invalid entry type: {entry_type}")
            continue
        if not subject_name.strip():
            errors.append("Subject or activity name is required.")
            continue
        if not start_t or not end_t or start_t >= end_t:
            errors.append(f"Invalid time range for '{subject_name.strip()}'.")
            continue

        rows.append(
            (
                stu_id,
                day_of_week,
                subject_name.strip(),
                start_t.strftime("%H:%M:%S"),
                end_t.strftime("%H:%M:%S"),
                location.strip(),
                entry_type,
            )
        )

    if not rows:
        return {"ok": False, "saved": 0, "errors": errors, "error": errors[0] if errors else "No valid entries."}

    conn = get_connection()
    cursor = conn.cursor()
    try:
        t0 = perf_time.perf_counter()
        cursor.executemany(
            """
            INSERT INTO Timetable_Master (
                Stu_ID, Day_Of_Week, Subject_Name, Start_Time, End_Time, Location, Entry_Type
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            rows,
        )
        conn.commit()
        record_perf_metric(sql_ms=(perf_time.perf_counter() - t0) * 1000)
        return {"ok": True, "saved": len(rows), "errors": errors}
    except mysql.connector.IntegrityError:
        return {"ok": False, "saved": 0, "errors": errors, "error": f"No student found with Stu_ID {stu_id}."}
    except mysql.connector.Error as err:
        return {"ok": False, "saved": 0, "errors": errors, "error": f"Database error: {err.msg}"}
    finally:
        cursor.close()
        conn.close()


def delete_timetable_entry(entry_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Timetable_Master WHERE Entry_ID = %s", (entry_id,))
        conn.commit()
        if cursor.rowcount == 0:
            return {"ok": False, "error": f"No timetable entry found with Entry_ID {entry_id}."}
        return {"ok": True, "Entry_ID": entry_id, "message": "Timetable entry removed."}
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}
    finally:
        cursor.close()
        conn.close()


def clear_student_timetable(stu_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM Timetable_Master WHERE Stu_ID = %s", (stu_id,))
        conn.commit()
        return {"ok": True, "deleted": cursor.rowcount, "message": "Timetable cleared."}
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}
    finally:
        cursor.close()
        conn.close()


def cancel_campus_order(order_id):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT Status FROM Order_Master WHERE Order_ID = %s", (order_id,))
        row = cursor.fetchone()
        if not row:
            return {"ok": False, "error": f"No order found with Order_ID {order_id}."}
        if row["Status"] != "Placed":
            return {"ok": False, "error": f"Only 'Placed' orders can be cancelled (current: {row['Status']})."}
        cursor.execute("UPDATE Order_Master SET Status = 'Cancelled' WHERE Order_ID = %s", (order_id,))
        conn.commit()
        return {"ok": True, "Order_ID": order_id, "status": "Cancelled", "message": f"Order #{order_id} cancelled."}
    except mysql.connector.Error as err:
        return {"ok": False, "error": f"Database error: {err.msg}"}
    finally:
        cursor.close()
        conn.close()
