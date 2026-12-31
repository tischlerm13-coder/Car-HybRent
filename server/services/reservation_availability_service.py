from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, Iterable, Optional, Sequence
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from supabase import Client

JERUSALEM_TIMEZONE_NAME = "Asia/Jerusalem"
RENTABLE_VEHICLE_STATUSES = ("available",)
STATION_RENTAL_MODELS = ("station_based", "hybrid")
NON_BLOCKING_INITIAL_STATUS = "PENDING_COMPLETION"
# בטבלת public.reservations הסטטוסים CONFIRMED ו-ACTIVE מייצגים השכרות מאושרות/פעילות שחוסמות זמינות.
# בקשות ראשוניות בסטטוס PENDING_COMPLETION (וכן CANCELLED / COMPLETED) אינן חוסמות זמינות.
BLOCKING_RESERVATION_STATUSES: tuple[str, ...] = ("CONFIRMED", "ACTIVE")

VEHICLES_TABLE_NAME = "vehicles"
BRANCHES_TABLE_NAME = "branches"
RESERVATIONS_TABLE_NAME = "reservations"


def get_jerusalem_now() -> datetime:
    """מחזיר את המועד הנוכחי לפי שעון ישראל (Asia/Jerusalem)."""
    return datetime.now(ZoneInfo(JERUSALEM_TIMEZONE_NAME))


def normalize_to_jerusalem(dt: datetime) -> datetime:
    """מנרמל אובייקט datetime לשעון ישראל (Asia/Jerusalem)."""
    jerusalem_tz = ZoneInfo(JERUSALEM_TIMEZONE_NAME)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=jerusalem_tz)
    return dt.astimezone(jerusalem_tz)


def parse_iso_datetime(value: Any) -> datetime:
    """ממיר מחרוזת ISO או datetime לשעון ישראל לצורך השוואת טווחי זמן מדויקת."""
    if isinstance(value, datetime):
        return normalize_to_jerusalem(value)
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.endswith("Z"):
            cleaned = f"{cleaned[:-1]}+00:00"
        return normalize_to_jerusalem(datetime.fromisoformat(cleaned))
    raise ValueError("מועד לא תקין")


def intervals_overlap(
    start_a: datetime,
    end_a: datetime,
    start_b: datetime,
    end_b: datetime,
) -> bool:
    """בודק חפיפה ממשית בין שני טווחי זמן חצי-פתוחים [start, end)."""
    return start_a < end_b and end_a > start_b


def has_overlapping_blocking_reservation(
    reservation_rows: Iterable[Dict[str, Any]],
    requested_start: datetime,
    requested_end: datetime,
    blocking_statuses: Sequence[str] = BLOCKING_RESERVATION_STATUSES,
) -> bool:
    """
    בודק האם קיימת בקשת שריון בסטטוס חוסם שחופפת לטווח המבוקש.
    בקשות בסטטוס PENDING_COMPLETION (שאינו נכלל ב-blocking_statuses) אינן חוסמות זמינות.
    """
    if not blocking_statuses:
        return False

    blocking_set = set(blocking_statuses)
    req_start = normalize_to_jerusalem(requested_start)
    req_end = normalize_to_jerusalem(requested_end)

    for row in reservation_rows:
        if row.get("status") not in blocking_set:
            continue
        existing_start = parse_iso_datetime(row.get("start_datetime"))
        existing_end = parse_iso_datetime(row.get("end_datetime"))
        if intervals_overlap(existing_start, existing_end, req_start, req_end):
            return True

    return False


def evaluate_vehicle_availability(
    vehicle: Optional[Dict[str, Any]],
    pickup_branch: Optional[Dict[str, Any]],
    return_branch: Optional[Dict[str, Any]],
    start_datetime: datetime,
    end_datetime: datetime,
    existing_reservations: Iterable[Dict[str, Any]] = (),
    now: Optional[datetime] = None,
    blocking_statuses: Sequence[str] = BLOCKING_RESERVATION_STATUSES,
) -> Dict[str, Any]:
    """מבצע את כל בדיקות ההתאמה והזמינות לפי סדר הדרישות ומחזיר תוצאה ברורה עם סיבה."""
    if not vehicle:
        return {
            "is_available": False,
            "reason_code": "VEHICLE_NOT_FOUND",
            "message": "הרכב המבוקש לא נמצא במערכת",
        }

    if vehicle.get("status") not in RENTABLE_VEHICLE_STATUSES:
        return {
            "is_available": False,
            "reason_code": "VEHICLE_STATUS_UNAVAILABLE",
            "message": "הרכב אינו נמצא בסטטוס זמין להשכרה",
        }

    rental_model = vehicle.get("rental_model")
    if rental_model == "free_floating" or rental_model not in STATION_RENTAL_MODELS:
        return {
            "is_available": False,
            "reason_code": "VEHICLE_RENTAL_MODEL_NOT_SUPPORTED",
            "message": "רכב שמודל ההשכרה שלו הוא השכרת רחוב בלבד אינו ניתן לשריון מתחנה",
        }

    if not pickup_branch or pickup_branch.get("is_active") is not True:
        return {
            "is_available": False,
            "reason_code": "PICKUP_BRANCH_UNAVAILABLE",
            "message": "סניף האיסוף שנבחר אינו קיים או אינו פעיל",
        }

    if not return_branch or return_branch.get("is_active") is not True:
        return {
            "is_available": False,
            "reason_code": "RETURN_BRANCH_UNAVAILABLE",
            "message": "סניף ההחזרה שנבחר אינו קיים או אינו פעיל",
        }

    reference_now = normalize_to_jerusalem(now) if now is not None else get_jerusalem_now()
    start_dt = normalize_to_jerusalem(start_datetime)
    end_dt = normalize_to_jerusalem(end_datetime)

    if start_dt < reference_now:
        return {
            "is_available": False,
            "reason_code": "START_IN_PAST",
            "message": "מועד התחלת ההשכרה אינו יכול להיות בעבר (לפי שעון ישראל)",
        }

    if end_dt <= start_dt:
        return {
            "is_available": False,
            "reason_code": "INVALID_DATE_RANGE",
            "message": "מועד ההחזרה חייב להיות מאוחר ממועד ההתחלה",
        }

    if has_overlapping_blocking_reservation(
        existing_reservations,
        requested_start=start_dt,
        requested_end=end_dt,
        blocking_statuses=blocking_statuses,
    ):
        return {
            "is_available": False,
            "reason_code": "RESERVATION_CONFLICT",
            "message": "הרכב אינו זמין בטווח התאריכים והשעות המבוקש",
        }

    return {
        "is_available": True,
        "reason_code": "AVAILABLE",
        "message": "הרכב מתאים וזמין לשריון בטווח המבוקש",
    }


def _fetch_by_id(supabase: Client, table_name: str, columns: str, record_id: str) -> Optional[Dict[str, Any]]:
    result = supabase.table(table_name).select(columns).eq("id", record_id).limit(1).execute()
    rows = result.data or []
    return rows[0] if rows else None


def check_vehicle_availability(
    supabase: Client,
    vehicle_id: str,
    pickup_branch_id: str,
    return_branch_id: str,
    start_datetime: datetime,
    end_datetime: datetime,
    now: Optional[datetime] = None,
    blocking_statuses: Sequence[str] = BLOCKING_RESERVATION_STATUSES,
) -> Dict[str, Any]:
    """שולף את נתוני הרכב, הסניפים ובקשות השריון הרלוונטיות ומבצע בדיקת זמינות ללא כתיבה למסד."""
    vehicle = _fetch_by_id(supabase, VEHICLES_TABLE_NAME, "id, status, rental_model", vehicle_id)
    pickup_branch = _fetch_by_id(supabase, BRANCHES_TABLE_NAME, "id, is_active", pickup_branch_id)
    return_branch = (
        pickup_branch
        if return_branch_id == pickup_branch_id
        else _fetch_by_id(supabase, BRANCHES_TABLE_NAME, "id, is_active", return_branch_id)
    )

    reservations_result = (
        supabase.table(RESERVATIONS_TABLE_NAME)
        .select("id, status, start_datetime, end_datetime")
        .eq("vehicle_id", vehicle_id)
        .execute()
    )
    existing_reservations = reservations_result.data or []

    evaluation = evaluate_vehicle_availability(
        vehicle=vehicle,
        pickup_branch=pickup_branch,
        return_branch=return_branch,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        existing_reservations=existing_reservations,
        now=now,
        blocking_statuses=blocking_statuses,
    )

    return {
        **evaluation,
        "vehicle_id": vehicle_id,
        "pickup_branch_id": pickup_branch_id,
        "return_branch_id": return_branch_id,
        "start_datetime": normalize_to_jerusalem(start_datetime),
        "end_datetime": normalize_to_jerusalem(end_datetime),
    }


def create_reservation_request(
    supabase: Client,
    user_id: int,
    vehicle_id: str,
    pickup_branch_id: str,
    return_branch_id: str,
    start_datetime: datetime,
    end_datetime: datetime,
    now: Optional[datetime] = None,
    blocking_statuses: Sequence[str] = BLOCKING_RESERVATION_STATUSES,
) -> Dict[str, Any]:
    """
    מאמת מחדש את כל תנאי הזמינות בצד השרת, ואם הרכב זמין יוצר בקשת שריון חדשה
    בסטטוס PENDING_COMPLETION (אינה חוסמת רכבים ואינה משנה את סטטוס הרכב).
    """
    availability = check_vehicle_availability(
        supabase=supabase,
        vehicle_id=vehicle_id,
        pickup_branch_id=pickup_branch_id,
        return_branch_id=return_branch_id,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        now=now,
        blocking_statuses=blocking_statuses,
    )
    if not availability["is_available"]:
        return {
            "created": False,
            "reason_code": availability["reason_code"],
            "message": availability["message"],
        }

    insert_data = {
        "user_id": user_id,
        "vehicle_id": vehicle_id,
        "pickup_branch_id": pickup_branch_id,
        "return_branch_id": return_branch_id,
        "start_datetime": availability["start_datetime"].isoformat(),
        "end_datetime": availability["end_datetime"].isoformat(),
        "status": NON_BLOCKING_INITIAL_STATUS,
    }
    created = supabase.table(RESERVATIONS_TABLE_NAME).insert(insert_data).execute()
    rows = created.data or []
    return {
        "created": True,
        "reservation": rows[0] if rows else None,
    }
