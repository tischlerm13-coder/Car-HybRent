from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Optional

if TYPE_CHECKING:
    from supabase import Client

VEHICLES_TABLE_NAME = "vehicles"
VEHICLE_SELECT_COLUMNS = (
    "id, license_plate, make, model, year, category_id, "
    "propulsion_type, rental_model, status, created_at, updated_at"
)
MAX_MANUFACTURER_QUERY_LENGTH = 100


class InvalidManufacturerQueryError(ValueError):
    """מופעל כאשר פרמטר החיפוש של היצרן חסר, ריק או אינו תקין."""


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


def aggregate_manufacturers(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    מאחד יצרנים ללא כפילויות (כולל הבדלי רווחים או אותיות גדולות/קטנות)
    וסופר את מספר הרכבים הרשומים לכל יצרן.
    """
    grouped: Dict[str, Dict[str, Any]] = {}

    for row in rows:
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
    """שולף את כל היצרנים הקיימים בטבלת vehicles ללא כפילויות ועם כמות רכבים לכל יצרן."""
    result = supabase.table(VEHICLES_TABLE_NAME).select("make").execute()
    return aggregate_manufacturers(result.data or [])


def search_vehicles_by_manufacturer(
    supabase: Client,
    manufacturer: Optional[str],
) -> List[Dict[str, Any]]:
    """מחפש רכבים לפי שם יצרן (התאמה מלאה או חלקית, ללא תלות באותיות גדולות/קטנות)."""
    cleaned = validate_manufacturer_query(manufacturer)
    pattern = f"%{escape_like(cleaned)}%"

    result = (
        supabase.table(VEHICLES_TABLE_NAME)
        .select(VEHICLE_SELECT_COLUMNS)
        .ilike("make", pattern)
        .order("make")
        .order("model")
        .order("year", desc=True)
        .execute()
    )
    return result.data or []
