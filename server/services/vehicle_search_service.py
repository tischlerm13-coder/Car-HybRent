from __future__ import annotations

from datetime import datetime
import re
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple

from services.reservation_availability_service import (
    BLOCKING_RESERVATION_STATUSES,
    RENTABLE_VEHICLE_STATUSES,
    RESERVATIONS_TABLE_NAME,
    STATION_RENTAL_MODELS,
    get_jerusalem_now,
    has_overlapping_blocking_reservation,
    parse_iso_datetime,
)

if TYPE_CHECKING:
    from supabase import Client

VEHICLES_TABLE_NAME = "vehicles"
VEHICLE_SELECT_COLUMNS = (
    "id, license_plate, make, model, year, category_id, "
    "propulsion_type, rental_model, status, created_at, updated_at"
)
MAX_MANUFACTURER_QUERY_LENGTH = 100
ISO_DATETIME_WITH_TIME_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?$"
)


class InvalidManufacturerQueryError(ValueError):
    """מופעל כאשר פרמטר החיפוש של היצרן חסר, ריק או אינו תקין."""


class InvalidDateTimeRangeError(ValueError):
    """מופעל כאשר מועדי החיפוש חסרים, בפורמט לא תקין או מגדירים טווח לא חוקי."""


def escape_like(value: str) -> str:
    """מנטרל תווי wildcard של PostgreSQL LIKE/ILIKE כדי שהחיפוש יטופל כטקסט מילולי."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def validate_manufacturer_query(manufacturer: Optional[str]) -> str:
    """
    מאמת ומנרמל פרמטר חיפוש לפי יצרן.
    מונע חיפוש לא מכוון כאשר לא הוזן יצרן או כאשר הקלט אינו תקין.
    """
    if manufacturer is None or not isinstance(manufacturer, str):
        raise InvalidManufacturerQueryError("נא להזין שם יצרן לחיפוש")

    cleaned = manufacturer.strip()
    if not cleaned:
        raise InvalidManufacturerQueryError("נא להזין שם יצרן לחיפוש")

    if len(cleaned) > MAX_MANUFACTURER_QUERY_LENGTH:
        raise InvalidManufacturerQueryError(
            f"שם היצרן לחיפוש יכול להכיל עד {MAX_MANUFACTURER_QUERY_LENGTH} תווים"
        )

    if any(ord(ch) < 32 for ch in cleaned):
        raise InvalidManufacturerQueryError("שם היצרן מכיל תווים לא תקינים")

    return cleaned


def is_reservable_rental_model(vehicle: Dict[str, Any]) -> bool:
    """בודק שמודל ההשכרה של הרכב מותר בחיפוש לשריון (station_based או hybrid, ללא free_floating)."""
    return vehicle.get("rental_model") in STATION_RENTAL_MODELS


def aggregate_manufacturers(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    מאחד יצרנים ללא כפילויות (כולל הבדלי רווחים או אותיות גדולות/קטנות)
    וסופר את מספר הרכבים הרשומים לכל יצרן.
    """
    grouped: Dict[str, Dict[str, Any]] = {}

    for row in rows:
        if "rental_model" in row and not is_reservable_rental_model(row):
            continue
        raw_make = row.get("make")
        if not isinstance(raw_make, str):
            continue
        cleaned_make = raw_make.strip()
        if not cleaned_make:
            continue

        key = cleaned_make.casefold()
        if key not in grouped:
            grouped[key] = {
                "manufacturer": cleaned_make,
                "vehicle_count": 1,
            }
        else:
            grouped[key]["vehicle_count"] += 1

    return sorted(grouped.values(), key=lambda item: item["manufacturer"].casefold())


def list_vehicle_manufacturers(supabase: Client) -> List[Dict[str, Any]]:
    """שולף את כל היצרנים של רכבים המתאימים לשריון (ללא free_floating) ללא כפילויות ועם כמות רכבים."""
    result = (
        supabase.table(VEHICLES_TABLE_NAME)
        .select("make")
        .in_("rental_model", list(STATION_RENTAL_MODELS))
        .execute()
    )
    return aggregate_manufacturers(result.data or [])


def search_vehicles_by_manufacturer(
    supabase: Client,
    manufacturer: Optional[str],
) -> List[Dict[str, Any]]:
    """מחפש רכבים המתאימים לשריון (station_based ו-hybrid בלבד, ללא free_floating) לפי שם יצרן."""
    cleaned = validate_manufacturer_query(manufacturer)
    pattern = f"%{escape_like(cleaned)}%"

    result = (
        supabase.table(VEHICLES_TABLE_NAME)
        .select(VEHICLE_SELECT_COLUMNS)
        .in_("rental_model", list(STATION_RENTAL_MODELS))
        .ilike("make", pattern)
        .order("make")
        .order("model")
        .order("year", desc=True)
        .execute()
    )
    return [vehicle for vehicle in (result.data or []) if is_reservable_rental_model(vehicle)]


def _parse_required_datetime(raw_value: Optional[str], field_label: str) -> datetime:
    if raw_value is None or not isinstance(raw_value, str) or not raw_value.strip():
        raise InvalidDateTimeRangeError(f"נא להזין {field_label}")

    cleaned = raw_value.strip()
    if not ISO_DATETIME_WITH_TIME_PATTERN.fullmatch(cleaned):
        raise InvalidDateTimeRangeError(
            f"פורמט {field_label} אינו תקין (נדרש תאריך ושעה בפורמט ISO, לדוגמה YYYY-MM-DDTHH:MM)"
        )

    try:
        return parse_iso_datetime(cleaned)
    except ValueError as exc:
        raise InvalidDateTimeRangeError(f"{field_label} אינו תאריך תקין בלוח השנה") from exc


def validate_search_datetime_range(
    start_datetime: Optional[str],
    end_datetime: Optional[str],
    now: Optional[datetime] = None,
) -> Tuple[datetime, datetime]:
    """מאמת את טווח מועדי ההתחלה והסיום לפי שעון ישראל (Asia/Jerusalem)."""
    start_dt = _parse_required_datetime(start_datetime, "מועד התחלת שכירות")
    end_dt = _parse_required_datetime(end_datetime, "מועד סיום שכירות")
    reference_now = now if now is not None else get_jerusalem_now()

    if start_dt < reference_now:
        raise InvalidDateTimeRangeError(
            "מועד התחלת השכירות אינו יכול להיות בעבר (לפי שעון ישראל)"
        )

    if end_dt <= start_dt:
        raise InvalidDateTimeRangeError("מועד סיום השכירות חייב להיות מאוחר ממועד ההתחלה")

    return start_dt, end_dt


def filter_available_vehicles_for_period(
    vehicles: List[Dict[str, Any]],
    reservations: List[Dict[str, Any]],
    start_dt: datetime,
    end_dt: datetime,
    blocking_statuses: Sequence[str] = BLOCKING_RESERVATION_STATUSES,
) -> List[Dict[str, Any]]:
    """
    מסנן רכבים הזמינים לכל אורך הטווח המבוקש:
    1. סטטוס הרכב מאפשר השכרה (available בלבד).
    2. מודל ההשכרה מאפשר שריון/השכרה מתחנה (station_based או hybrid; ללא free_floating).
    3. אין השכרה/שריון בסטטוס חוסם החופף לטווח המבוקש.
    """
    reservations_by_vehicle: Dict[str, List[Dict[str, Any]]] = {}
    for reservation in reservations:
        vehicle_id = reservation.get("vehicle_id")
        if vehicle_id is not None:
            reservations_by_vehicle.setdefault(str(vehicle_id), []).append(reservation)

    available_vehicles: List[Dict[str, Any]] = []
    for vehicle in vehicles:
        if vehicle.get("status") not in RENTABLE_VEHICLE_STATUSES:
            continue
        if vehicle.get("rental_model") not in STATION_RENTAL_MODELS:
            continue

        vehicle_reservations = reservations_by_vehicle.get(str(vehicle.get("id")), [])
        if has_overlapping_blocking_reservation(
            vehicle_reservations,
            requested_start=start_dt,
            requested_end=end_dt,
            blocking_statuses=blocking_statuses,
        ):
            continue

        available_vehicles.append(vehicle)

    return available_vehicles


def search_available_vehicles_by_datetime(
    supabase: Client,
    start_datetime: Optional[str],
    end_datetime: Optional[str],
    now: Optional[datetime] = None,
    blocking_statuses: Sequence[str] = BLOCKING_RESERVATION_STATUSES,
) -> List[Dict[str, Any]]:
    """מחזיר רכבים הזמינים לכל טווח התאריכים והשעות המבוקש, ללא שינוי מצב הרכבים."""
    start_dt, end_dt = validate_search_datetime_range(start_datetime, end_datetime, now=now)

    vehicles_result = (
        supabase.table(VEHICLES_TABLE_NAME)
        .select(VEHICLE_SELECT_COLUMNS)
        .eq("status", RENTABLE_VEHICLE_STATUSES[0])
        .in_("rental_model", list(STATION_RENTAL_MODELS))
        .order("make")
        .order("model")
        .order("year", desc=True)
        .execute()
    )
    candidate_vehicles = vehicles_result.data or []
    if not candidate_vehicles:
        return []

    vehicle_ids = [str(v["id"]) for v in candidate_vehicles if v.get("id") is not None]
    if not vehicle_ids:
        return []

    reservations_query = (
        supabase.table(RESERVATIONS_TABLE_NAME)
        .select("id, vehicle_id, status, start_datetime, end_datetime")
        .in_("vehicle_id", vehicle_ids)
    )
    if blocking_statuses:
        reservations_query = reservations_query.in_("status", list(blocking_statuses))

    reservations_result = reservations_query.execute()
    candidate_reservations = reservations_result.data or []

    return filter_available_vehicles_for_period(
        vehicles=candidate_vehicles,
        reservations=candidate_reservations,
        start_dt=start_dt,
        end_dt=end_dt,
        blocking_statuses=blocking_statuses,
    )
