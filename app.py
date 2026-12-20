import base64
from datetime import date, datetime, time
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import time as perf_time
from urllib.parse import parse_qs, urlparse
import mysql.connector

from db import (
    get_connection,
    get_perf_metrics,
    get_restaurants,
    reset_perf_metrics,
)
from timetable_parser import detect_break_timings, parse_timetable_file, parse_timetable_text
from campus_break import (
    BREAK_SLOTS,
    DAYS_OF_WEEK,
    DROP_ZONES,
    ENTRY_TYPES,
    RUNNER_FEE,
    add_timetable_entries_bulk,
    add_timetable_entry,
    cancel_campus_order,
    clear_student_timetable,
    delete_timetable_entry,
    get_colleges,
    get_full_menu,
    get_orders,
    get_timetable,
    login_student,
    place_campus_order,
    preview_campus_order,
    signup_student,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}


class CustomJSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, (datetime, date, time)):
            return obj.isoformat()
        return super().default(obj)


def _parse_optional_time(raw_time):
    if not raw_time:
        return None
    try:
        return datetime.strptime(str(raw_time).strip(), "%H:%M").time()
    except ValueError:
        return None


def _check_db_health():
    try:
        conn = get_connection()
        conn.close()
        return True, None
    except mysql.connector.Error as err:
        return False, err.msg


class CampusBreakHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"[{self.log_date_time_string()}] {format % args}")

    def _send_json(self, status_code, payload, total_ms=None):
        body = json.dumps(payload, cls=CustomJSONEncoder).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if total_ms is not None:
            self.send_header("X-Response-Time-Ms", f"{total_ms:.1f}")
        self.end_headers()
        self.wfile.write(body)

    def _log_perf(self, method, path, status_code, start_ts):
        total_ms = (perf_time.perf_counter() - start_ts) * 1000
        metrics = get_perf_metrics()
        print(
            f"[PERF] {method} {path} -> {status_code} "
            f"total={total_ms:.1f}ms conn={metrics['conn_ms']}ms "
            f"sql={metrics['sql_ms']}ms cache={metrics['cache_hit']}"
        )
        return total_ms

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_static(self, rel_path, head_only=False):
        target = (STATIC_DIR / rel_path).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self._send_json(404, {"ok": False, "error": "Not found"})
            return
        content = target.read_bytes()
        mime = MIME_TYPES.get(target.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        if not head_only:
            self.wfile.write(content)

    def do_HEAD(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/" or path == "/index.html":
            return self._serve_static("index.html", head_only=True)
        if path in ("/styles.css", "/app.js"):
            return self._serve_static(path.lstrip("/"), head_only=True)
        if path in ("/health", "/api/health"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            return self._serve_static("index.html")
        if path in ("/styles.css", "/app.js"):
            return self._serve_static(path.lstrip("/"))
        if path in ("/health", "/api/health"):
            return self._send_json(200, {"ok": True, "status": "healthy"})

        reset_perf_metrics()
        req_start = perf_time.perf_counter()

        try:
            if path == "/api/meta":
                db_ok, db_err = _check_db_health()
                slots = [
                    {
                        "slot_id": sid,
                        "label": info["label"],
                        "cutoff": info["cutoff"].strftime("%H:%M"),
                        "window": info["window"],
                    }
                    for sid, info in BREAK_SLOTS.items()
                ]
                total_ms = self._log_perf("GET", path, 200, req_start)
                return self._send_json(
                    200,
                    {
                        "ok": True,
                        "db_connected": db_ok,
                        "db_error": db_err,
                        "slots": slots,
                        "drop_zones": DROP_ZONES,
                        "days_of_week": DAYS_OF_WEEK,
                        "entry_types": ENTRY_TYPES,
                        "runner_fee": RUNNER_FEE,
                    },
                    total_ms=total_ms,
                )

            if path == "/api/colleges":
                colleges = get_colleges()
                total_ms = self._log_perf("GET", path, 200, req_start)
                return self._send_json(200, {"ok": True, "colleges": colleges}, total_ms=total_ms)

            if path == "/api/restaurants":
                restaurants = get_restaurants()
                total_ms = self._log_perf("GET", path, 200, req_start)
                return self._send_json(200, {"ok": True, "restaurants": restaurants}, total_ms=total_ms)

            if path == "/api/menu":
                rest_id = query.get("restaurant_id", [None])[0]
                rid = int(rest_id) if rest_id else None
                menu = get_full_menu(rid)
                total_ms = self._log_perf("GET", path, 200, req_start)
                return self._send_json(200, {"ok": True, "menu": menu}, total_ms=total_ms)

            if path == "/api/orders":
                stu_id = query.get("stu_id", [None])[0]
                sid = int(stu_id) if stu_id else None
                orders = get_orders(sid)
                total_ms = self._log_perf("GET", path, 200, req_start)
                return self._send_json(200, {"ok": True, "orders": orders}, total_ms=total_ms)

            if path == "/api/timetable":
                stu_id = query.get("stu_id", [None])[0]
                sid = int(stu_id) if stu_id else None
                timetable = get_timetable(sid)
                total_ms = self._log_perf("GET", path, 200, req_start)
                return self._send_json(200, {"ok": True, "timetable": timetable}, total_ms=total_ms)

            return self._send_json(404, {"ok": False, "error": "Endpoint not found"})
        except mysql.connector.Error as err:
            total_ms = self._log_perf("GET", path, 503, req_start)
            return self._send_json(503, {"ok": False, "error": f"Database error: {err.msg}"}, total_ms=total_ms)
        except ValueError:
            return self._send_json(400, {"ok": False, "error": "Invalid query parameter"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            data = self._read_json_body()
        except json.JSONDecodeError:
            return self._send_json(400, {"ok": False, "error": "Invalid JSON body"})

        try:
            if path == "/api/students":
                res = signup_student(
                    data.get("name", ""),
                    data.get("email", ""),
                    data.get("mob_no", ""),
                    data.get("college_name", ""),
                    data.get("password", ""),
                )
                return self._send_json(201 if res["ok"] else 400, res)

            if path == "/api/login":
                res = login_student(data.get("email", ""), data.get("password", ""))
                return self._send_json(200 if res["ok"] else 401, res)

            if path == "/api/timetable":
                res = add_timetable_entry(
                    stu_id=int(data.get("stu_id", 0)),
                    day_of_week=data.get("day_of_week", ""),
                    subject_name=data.get("subject_name", ""),
                    start_time=data.get("start_time", ""),
                    end_time=data.get("end_time", ""),
                    location=data.get("location", ""),
                    entry_type=data.get("entry_type", "Lecture"),
                )
                return self._send_json(201 if res["ok"] else 400, res)

            if path == "/api/timetable/delete":
                res = delete_timetable_entry(int(data.get("entry_id", 0)))
                return self._send_json(200 if res["ok"] else 400, res)

            if path == "/api/timetable/clear":
                stu_id = int(data.get("stu_id", 0))
                if not stu_id:
                    return self._send_json(400, {"ok": False, "error": "stu_id is required."})
                res = clear_student_timetable(stu_id)
                return self._send_json(200 if res["ok"] else 400, res)

            if path == "/api/timetable/import":
                filename = data.get("filename", "")
                b64_data = data.get("content_base64", "")
                if not b64_data:
                    return self._send_json(400, {"ok": False, "error": "No file data provided."})
                if "," in b64_data and b64_data.startswith("data:"):
                    b64_data = b64_data.split(",", 1)[1]
                try:
                    raw_bytes = base64.b64decode(b64_data)
                except Exception:
                    return self._send_json(400, {"ok": False, "error": "Invalid base64 file encoding."})

                try:
                    parsed_tt = parse_timetable_file(filename, raw_bytes)
                except (RuntimeError, ValueError, OSError) as err:
                    return self._send_json(400, {"ok": False, "error": str(err)})
                return self._send_json(200, {"ok": True, **parsed_tt})

            if path == "/api/timetable/bulk":
                stu_id = int(data.get("stu_id", 0))
                entries = data.get("entries", [])
                if not stu_id or not isinstance(entries, list) or not entries:
                    return self._send_json(400, {"ok": False, "error": "stu_id and non-empty entries list are required."})

                bulk_res = add_timetable_entries_bulk(stu_id, entries)
                saved = bulk_res.get("saved", 0)
                return self._send_json(
                    201 if saved > 0 else 400,
                    {
                        "ok": saved > 0,
                        "saved": saved,
                        "errors": bulk_res.get("errors", []),
                        "message": f"Saved {saved} timetable entries!" if saved > 0 else bulk_res.get("error", "Failed to save entries"),
                    },
                )

            if path == "/api/timetable/sample":
                stu_id = int(data.get("stu_id", 0))
                if not stu_id:
                    return self._send_json(400, {"ok": False, "error": "stu_id is required."})

                sample_text = "\n".join([
                    "Monday 09:00 - 10:15 Data Structures",
                    "Monday 11:00 - 12:30 Database Systems Lab",
                    "Monday 13:00 - 14:00 Lunch Break",
                    "Monday 14:00 - 15:30 Operating Systems",
                    "Tuesday 09:00 - 10:15 Computer Networks",
                    "Tuesday 11:00 - 12:45 Software Engineering",
                    "Tuesday 13:00 - 14:00 Lunch Break",
                    "Tuesday 17:00 - 19:00 Evening Break",
                    "Wednesday 09:00 - 10:15 Machine Learning",
                    "Wednesday 11:00 - 12:30 Web Technologies Lab",
                    "Wednesday 13:00 - 14:00 Lunch Break",
                    "Thursday 09:15 - 10:15 Discrete Mathematics",
                    "Thursday 11:00 - 12:30 Cloud Computing",
                    "Thursday 13:00 - 14:00 Lunch Break",
                    "Friday 09:00 - 10:15 Artificial Intelligence",
                    "Friday 11:00 - 12:30 Compiler Design",
                    "Friday 13:00 - 14:00 Lunch Break",
                    "Saturday 10:00 - 11:30 Seminar",
                    "Saturday 13:00 - 14:00 Lunch Break",
                ])
                entries = parse_timetable_text(sample_text)
                breaks, matching_slots = detect_break_timings(entries)
                to_save = [
                    {
                        "day_of_week": item["day_of_week"],
                        "subject_name": item["subject_name"],
                        "start_time": item["start_time"],
                        "end_time": item["end_time"],
                        "location": item.get("location", "AB-1"),
                        "entry_type": item["entry_type"],
                    }
                    for item in (entries + [b for b in breaks if b.get("source") == "Detected Gap"])
                ]

                bulk_res = add_timetable_entries_bulk(stu_id, to_save)
                saved = bulk_res.get("saved", 0)

                return self._send_json(
                    201 if saved > 0 else 400,
                    {
                        "ok": saved > 0,
                        "saved": saved,
                        "breaks_count": len(breaks),
                        "matching_slots": matching_slots,
                        "message": f"Loaded sample timetable ({saved} entries, {len(breaks)} break timings detected)!",
                    },
                )

            if path == "/api/orders/preview":
                res = preview_campus_order(
                    stu_id=int(data.get("stu_id", 0)),
                    food_id=int(data.get("food_id", 0)),
                    quantity=int(data.get("quantity", 0)),
                    slot_id=int(data.get("slot_id", 0)),
                    drop_zone=data.get("drop_zone", ""),
                    current_time=_parse_optional_time(data.get("test_time")),
                )
                return self._send_json(200 if res["ok"] else 400, res)

            if path == "/api/orders":
                res = place_campus_order(
                    stu_id=int(data.get("stu_id", 0)),
                    food_id=int(data.get("food_id", 0)),
                    quantity=int(data.get("quantity", 0)),
                    slot_id=int(data.get("slot_id", 0)),
                    drop_zone=data.get("drop_zone", ""),
                    current_time=_parse_optional_time(data.get("test_time")),
                )
                return self._send_json(201 if res["ok"] else 400, res)

            if path == "/api/orders/cancel":
                res = cancel_campus_order(int(data.get("order_id", 0)))
                return self._send_json(200 if res["ok"] else 400, res)

            return self._send_json(404, {"ok": False, "error": "Endpoint not found"})
        except mysql.connector.Error as err:
            return self._send_json(503, {"ok": False, "error": f"Database error: {err.msg}"})
        except (TypeError, ValueError):
            return self._send_json(400, {"ok": False, "error": "Invalid numeric field in request"})

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if path == "/api/timetable":
                entry_id = query.get("entry_id", [None])[0]
                if not entry_id:
                    return self._send_json(400, {"ok": False, "error": "entry_id is required"})
                res = delete_timetable_entry(int(entry_id))
                return self._send_json(200 if res["ok"] else 400, res)
            return self._send_json(404, {"ok": False, "error": "Endpoint not found"})
        except mysql.connector.Error as err:
            return self._send_json(503, {"ok": False, "error": f"Database error: {err.msg}"})
        except ValueError:
            return self._send_json(400, {"ok": False, "error": "Invalid numeric field in request"})


def _warmup_pool_and_cache():
    """Warm up the connection pool and static reference caches in the background."""
    try:
        get_colleges()
        get_restaurants()
        get_full_menu()
    except Exception as exc:
        print(f"[WARMUP] Skipped or failed: {exc}")


def run_server(host=None, port=None):
    bind_host = host or os.getenv("HOST", "0.0.0.0")
    bind_port = int(port if port is not None else os.getenv("PORT", "8000"))
    server = ThreadingHTTPServer((bind_host, bind_port), CampusBreakHandler)
    threading.Thread(target=_warmup_pool_and_cache, daemon=True).start()
    print(f"Campus Break Web App running on {bind_host}:{bind_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
        server.server_close()


if __name__ == "__main__":
    run_server()
