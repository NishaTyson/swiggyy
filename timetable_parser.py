import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image
from pypdf import PdfReader

from campus_break import BREAK_SLOTS, DAYS_OF_WEEK

_DAY_ALIASES = {
    "mon": "Monday",
    "monday": "Monday",
    "tue": "Tuesday",
    "tues": "Tuesday",
    "tuesday": "Tuesday",
    "wed": "Wednesday",
    "wednesday": "Wednesday",
    "thu": "Thursday",
    "thur": "Thursday",
    "thurs": "Thursday",
    "thursday": "Thursday",
    "fri": "Friday",
    "friday": "Friday",
    "sat": "Saturday",
    "saturday": "Saturday",
}

_DAY_PATTERN = re.compile(
    r"\b(mon(?:day)?|tue(?:s|sday)?|wed(?:nesday)?|thu(?:rs|rsday|r)?|fri(?:day)?|sat(?:urday)?)\b",
    re.IGNORECASE,
)

_TIME_RANGE_PATTERN = re.compile(
    r"(\d{1,2}[:.]\d{2}\s*(?:am|pm)?)\s*(?:-|–|—|to)\s*(\d{1,2}[:.]\d{2}\s*(?:am|pm)?)",
    re.IGNORECASE,
)

_BREAK_KEYWORDS = ("break", "lunch", "recess", "free", "gap", "interval", "leisure", "tiffin", "meal", "snack", "tea")


def _to_24h_hhmm(raw_time):
    text = raw_time.strip().lower().replace(".", ":")
    ampm = None
    if text.endswith("am") or text.endswith("pm"):
        ampm = text[-2:]
        text = text[:-2].strip()
    parts = text.split(":")
    if len(parts) != 2:
        return None
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError:
        return None
    if not (0 <= minute <= 59):
        return None
    if ampm == "pm" and hour < 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    elif ampm is None and 1 <= hour <= 7:
        # College timetables without AM/PM use 1:00-7:59 for afternoon/evening slots
        hour += 12
    if not (0 <= hour <= 23):
        return None
    return f"{hour:02d}:{minute:02d}"


def _hhmm_to_mins(hhmm):
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def _mins_to_hhmm(mins):
    return f"{mins // 60:02d}:{mins % 60:02d}"


def _infer_entry_type(subject):
    low = subject.lower()
    if any(k in low for k in _BREAK_KEYWORDS):
        return "Free Slot"
    if "lab" in low or "practical" in low:
        return "Lab"
    if "tutorial" in low or "tut" in low:
        return "Tutorial"
    return "Lecture"


def _run_windows_ocr(image_path):
    ps_script = r"""
param([string]$ImgPath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function AwaitOp($op, $resultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($resultType).Invoke($null, @($op))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$file = AwaitOp ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImgPath)) ([Windows.Storage.StorageFile])
$stream = AwaitOp ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = AwaitOp ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = AwaitOp ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$result = AwaitOp ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
foreach ($line in $result.Lines) {
    Write-Output $line.Text
}
"""
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8") as tf:
        tf.write(ps_script)
        ps_path = tf.name

    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_path, "-ImgPath", str(image_path)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or "Windows OCR failed.")
        return proc.stdout.strip()
    finally:
        try:
            os.remove(ps_path)
        except OSError:
            pass


def extract_text_from_image_bytes(raw_bytes):
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    # Upscale small screenshots for cleaner OCR recognition
    if img.width < 1000:
        scale = max(2, 1000 // max(img.width, 1))
        img = img.resize((img.width * scale, img.height * scale), Image.Resampling.LANCZOS)

    if sys.platform == "win32":
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_png = Path(tf.name)
        try:
            img.save(tmp_png, format="PNG")
            return _run_windows_ocr(tmp_png)
        finally:
            try:
                tmp_png.unlink(missing_ok=True)
            except OSError:
                pass

    if shutil.which("tesseract"):
        try:
            import pytesseract
        except ImportError as exc:
            raise RuntimeError(
                "pytesseract is not installed. Install dependencies from requirements.txt or upload a text-based PDF."
            ) from exc
        return pytesseract.image_to_string(img).strip()

    raise RuntimeError(
        "Image OCR is not available in this Linux environment because the 'tesseract' binary is not installed. "
        "Please upload a text-based PDF timetable or add entries manually."
    )


def extract_text_from_pdf_bytes(raw_bytes):
    reader = PdfReader(io.BytesIO(raw_bytes))
    chunks = []
    for page in reader.pages:
        txt = (page.extract_text() or "").strip()
        if txt:
            chunks.append(txt)

    if chunks:
        return "\n".join(chunks)

    # Scanned PDF fallback: OCR embedded images
    ocr_chunks = []
    for page in reader.pages:
        for img_obj in getattr(page, "images", []):
            try:
                ocr_txt = extract_text_from_image_bytes(img_obj.data)
                if ocr_txt:
                    ocr_chunks.append(ocr_txt)
            except Exception:
                continue
    return "\n".join(ocr_chunks)


def _extract_time_pair(m):
    start_hhmm = _to_24h_hhmm(m.group(1))
    end_hhmm = _to_24h_hhmm(m.group(2))
    if not start_hhmm or not end_hhmm:
        return None
    if _hhmm_to_mins(start_hhmm) >= _hhmm_to_mins(end_hhmm):
        end_h, end_m = map(int, end_hhmm.split(":"))
        if end_h < 12:
            end_hhmm = f"{end_h + 12:02d}:{end_m:02d}"
    if _hhmm_to_mins(start_hhmm) >= _hhmm_to_mins(end_hhmm):
        return None
    return start_hhmm, end_hhmm


def parse_timetable_text(raw_text):
    entries = []
    current_day = None
    seen = set()
    header_times = []

    lines = [re.sub(r"\s+", " ", ln).strip() for ln in raw_text.splitlines()]
    lines = [ln for ln in lines if ln]

    # Pre-scan all days mentioned anywhere in the timetable
    days_in_doc = []
    for ln in lines:
        for dm in _DAY_PATTERN.finditer(ln):
            d_norm = _DAY_ALIASES.get(dm.group(1).lower())
            if d_norm and d_norm not in days_in_doc:
                days_in_doc.append(d_norm)
    fallback_days = days_in_doc if days_in_doc else DAYS_OF_WEEK

    def _add_entry(day_name, subject, start_hhmm, end_hhmm, entry_type):
        key = (day_name, start_hhmm, end_hhmm, subject.lower())
        if key in seen:
            return
        seen.add(key)
        entries.append(
            {
                "day_of_week": day_name,
                "subject_name": subject,
                "start_time": start_hhmm,
                "end_time": end_hhmm,
                "location": "",
                "entry_type": entry_type,
            }
        )

    for line in lines:
        day_match = _DAY_PATTERN.search(line)
        if day_match:
            current_day = _DAY_ALIASES.get(day_match.group(1).lower(), current_day)

        time_matches = list(_TIME_RANGE_PATTERN.finditer(line))

        # Case 1: Grid header line (2+ time ranges on a line with no day name)
        if len(time_matches) >= 2 and not day_match and current_day is None:
            parsed_pairs = []
            for m in time_matches:
                pair = _extract_time_pair(m)
                if pair:
                    parsed_pairs.append(pair)
            if parsed_pairs:
                header_times = parsed_pairs
                # If the header line itself has a break/lunch label, record it for all days
                cleaned_hdr = _TIME_RANGE_PATTERN.sub(" ", line)
                cleaned_hdr = re.sub(r"[|•,;:\-\[\]()]+", " ", cleaned_hdr)
                cleaned_hdr = re.sub(r"\s+", " ", cleaned_hdr).strip()
                if cleaned_hdr and any(k in cleaned_hdr.lower() for k in _BREAK_KEYWORDS):
                    for s_hhmm, e_hhmm in header_times:
                        for d in fallback_days:
                            _add_entry(d, "Break", s_hhmm, e_hhmm, "Free Slot")
                continue

        # Case 2: Day row in a grid timetable (day name present, no inline time ranges, header_times known)
        if not time_matches and day_match and header_times:
            row_day = _DAY_ALIASES.get(day_match.group(1).lower(), current_day)
            rest = _DAY_PATTERN.sub(" ", line).strip()
            # Split by separators (|, tabs, multiple spaces) or words
            cells = [c.strip() for c in re.split(r"\s*[|,/]+\s*|\s{2,}", rest) if c.strip()]
            if len(cells) <= 1 and rest:
                cells = rest.split()
            for idx, (s_hhmm, e_hhmm) in enumerate(header_times):
                cell_text = cells[idx] if idx < len(cells) else "Scheduled Class"
                if not cell_text or cell_text in ("-", "--", "NA", "N/A"):
                    continue
                etype = _infer_entry_type(cell_text)
                subj = (
                    "Break"
                    if cell_text.lower() == "break"
                    else (f"{cell_text.title()} Break" if etype == "Free Slot" and cell_text.lower() in ("lunch", "recess") else cell_text[:120])
                )
                _add_entry(row_day, subj, s_hhmm, e_hhmm, etype)
            continue

        if not time_matches:
            continue

        # Case 3: Standard line with time range(s)
        target_days = [current_day] if current_day else fallback_days
        for m in time_matches:
            pair = _extract_time_pair(m)
            if not pair:
                continue
            start_hhmm, end_hhmm = pair

            cleaned = line[: m.start()] + " " + line[m.end() :]
            cleaned = _DAY_PATTERN.sub(" ", cleaned)
            cleaned = re.sub(r"[|•,;:\-\[\]()]+", " ", cleaned)
            cleaned = re.sub(r"\s+", " ", cleaned).strip()
            subject = cleaned[:120] if cleaned else "Scheduled Class"

            entry_type = _infer_entry_type(subject)
            if entry_type == "Free Slot" and subject.lower() in ("lunch", "recess"):
                subject = f"{subject.title()} Break"
            elif entry_type == "Free Slot" and subject.lower() == "break":
                subject = "Break"

            for d in target_days:
                _add_entry(d, subject, start_hhmm, end_hhmm, entry_type)

    # Propagate vertically-merged Break / Lunch columns across all days in the timetable
    # unless a day already has a scheduled class overlapping that break time.
    break_entries = [e for e in entries if e["entry_type"] == "Free Slot"]
    for brk in break_entries:
        b_start = _hhmm_to_mins(brk["start_time"])
        b_end = _hhmm_to_mins(brk["end_time"])
        for d in fallback_days:
            has_class_overlap = any(
                e["day_of_week"] == d
                and e["entry_type"] != "Free Slot"
                and _hhmm_to_mins(e["start_time"]) < b_end
                and _hhmm_to_mins(e["end_time"]) > b_start
                for e in entries
            )
            if not has_class_overlap:
                _add_entry(d, brk["subject_name"], brk["start_time"], brk["end_time"], "Free Slot")

    return entries


def detect_break_timings(entries):
    """Find explicit Free Slots and gaps between classes, then match Campus Break slots."""
    by_day = {d: [] for d in DAYS_OF_WEEK}
    explicit_breaks = []

    for e in entries:
        is_break_name = any(k in e["subject_name"].lower() for k in _BREAK_KEYWORDS)
        if e["entry_type"] == "Free Slot" or is_break_name:
            explicit_breaks.append({**e, "entry_type": "Free Slot", "source": "Timetable Break"})
        elif e["day_of_week"] in by_day:
            by_day[e["day_of_week"]].append(e)

    explicit_keys = {(b["day_of_week"], b["start_time"], b["end_time"]) for b in explicit_breaks}
    gap_breaks = []
    for day, day_classes in by_day.items():
        if len(day_classes) < 2:
            continue
        sorted_cls = sorted(day_classes, key=lambda x: _hhmm_to_mins(x["start_time"]))
        for i in range(len(sorted_cls) - 1):
            end_m = _hhmm_to_mins(sorted_cls[i]["end_time"])
            next_start_m = _hhmm_to_mins(sorted_cls[i + 1]["start_time"])
            gap = next_start_m - end_m
            if 10 <= gap <= 120:
                s_hhmm = _mins_to_hhmm(end_m)
                e_hhmm = _mins_to_hhmm(next_start_m)
                if (day, s_hhmm, e_hhmm) in explicit_keys:
                    continue
                gap_breaks.append(
                    {
                        "day_of_week": day,
                        "subject_name": f"Break ({gap} min gap)",
                        "start_time": s_hhmm,
                        "end_time": e_hhmm,
                        "location": "",
                        "entry_type": "Free Slot",
                        "source": "Detected Gap",
                    }
                )

    all_breaks = explicit_breaks + gap_breaks

    # Match Campus Break delivery slots against classes
    slot_windows = {
        1: (10 * 60 + 30, 10 * 60 + 50),
        2: (13 * 60, 13 * 60 + 30),
        3: (16 * 60 + 30, 16 * 60 + 50),
    }
    matching_slots = []
    active_days = sorted({e["day_of_week"] for e in entries})
    for day in active_days:
        day_classes = [e for e in entries if e["day_of_week"] == day and e["entry_type"] != "Free Slot"]
        for slot_id, info in BREAK_SLOTS.items():
            s_start, s_end = slot_windows[slot_id]
            overlaps = any(
                _hhmm_to_mins(c["start_time"]) < s_end and _hhmm_to_mins(c["end_time"]) > s_start
                for c in day_classes
            )
            if not overlaps:
                matching_slots.append(
                    {
                        "day_of_week": day,
                        "slot_id": slot_id,
                        "label": info["label"],
                        "window": info["window"],
                    }
                )

    return all_breaks, matching_slots


def parse_timetable_file(filename, raw_bytes):
    ext = Path(filename or "").suffix.lower()
    if ext == ".pdf" or raw_bytes[:4] == b"%PDF":
        raw_text = extract_text_from_pdf_bytes(raw_bytes)
    else:
        raw_text = extract_text_from_image_bytes(raw_bytes)

    entries = parse_timetable_text(raw_text)
    breaks, matching_slots = detect_break_timings(entries)
    return {
        "raw_text": raw_text,
        "entries": entries,
        "breaks": breaks,
        "matching_slots": matching_slots,
    }
