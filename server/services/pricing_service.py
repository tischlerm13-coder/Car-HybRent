from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional

from services.reservation_availability_service import normalize_to_jerusalem

if TYPE_CHECKING:
    from supabase import Client

CURRENCY = "ILS"
VAT_RATE = Decimal("0.18")
TWO_PLACES = Decimal("0.01")
MINUTES_PER_HOUR = 60
MINUTES_PER_DAY = 1440
HOURS_PER_DAY = Decimal(24)

VEHICLES_TABLE_NAME = "vehicles"
CATEGORIES_TABLE_NAME = "vehicle_categories"


class PricingError(ValueError):
    """שגיאת בסיס בשירות התמחור."""


class InvalidPricingRangeError(PricingError):
    """מועד התחלה/סיום לא תקין לחישוב תמחור."""


class InvalidPricingDataError(PricingError):
    """נתוני תעריף או תוספת אינם תקינים."""


class VehicleNotFoundError(PricingError):
    """הרכב המבוקש לא נמצא."""


class CategoryNotFoundError(PricingError):
    """קטגוריית הרכב המשויכת לא נמצאה."""


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _to_decimal(value: Any, field_name: str, allow_negative: bool = False) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise InvalidPricingDataError(f"ערך לא תקין עבור {field_name}")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise InvalidPricingDataError(f"ערך לא תקין עבור {field_name}") from exc

    if not dec.is_finite():
        raise InvalidPricingDataError(f"הערך עבור {field_name} חייב להיות מספר סופי")
    if not allow_negative and dec < 0:
        raise InvalidPricingDataError(f"הערך עבור {field_name} אינו יכול להיות שלילי")
    return dec


def _calculate_billable_minutes(start_dt: datetime, end_dt: datetime) -> int:
    """מחשב משך השכרה בדקות שלמות (עיגול כלפי מעלה אם יש שניות/מיקרו-שניות) ללא float."""
    delta = end_dt - start_dt
    extra_minute = 1 if (delta.seconds % 60 > 0 or delta.microseconds > 0) else 0
    return delta.days * MINUTES_PER_DAY + (delta.seconds // 60) + extra_minute


def _build_line_item(
    code: str,
    label: str,
    amount: Decimal,
    quantity: Optional[int] = None,
    unit_price: Optional[Decimal] = None,
    note: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "code": code,
        "label": label,
        "amount": _round_money(amount),
        "quantity": quantity,
        "unit_price": _round_money(unit_price) if unit_price is not None else None,
        "note": note,
    }


def calculate_price_breakdown(
    rates: Dict[str, Any],
    start_datetime: datetime,
    end_datetime: datetime,
    driver_profile_adjustment: Any = Decimal("0.00"),
    special_time_adjustment: Any = Decimal("0.00"),
    extras: Iterable[Dict[str, Any]] = (),
    estimated_km: Any = Decimal("0"),
) -> Dict[str, Any]:
    """
    מחשב פירוט מחיר שקוף ומדויק בשימוש ב-Decimal בלבד (ללא float בחישובים).
    כל הרכיבים מפורטים בשורות נפרדות ב-line_items, ו-total_amount שווה בדיוק לסכום השורות.
    """
    start_dt = normalize_to_jerusalem(start_datetime)
    end_dt = normalize_to_jerusalem(end_datetime)

    if end_dt <= start_dt:
        raise InvalidPricingRangeError("מועד ההחזרה חייב להיות מאוחר ממועד ההתחלה")

    rate_per_minute = _round_money(_to_decimal(rates.get("rate_per_minute"), "rate_per_minute"))
    rate_per_hour = _round_money(_to_decimal(rates.get("rate_per_hour"), "rate_per_hour"))
    max_daily_rate = _round_money(_to_decimal(rates.get("max_daily_rate"), "max_daily_rate"))
    rate_per_km = _round_money(_to_decimal(rates.get("rate_per_km"), "rate_per_km"))

    driver_adj = _round_money(
        _to_decimal(driver_profile_adjustment, "driver_profile_adjustment", allow_negative=True)
    )
    special_time_adj = _round_money(
        _to_decimal(special_time_adjustment, "special_time_adjustment", allow_negative=True)
    )
    km_value = _to_decimal(estimated_km, "estimated_km")

    total_minutes = _calculate_billable_minutes(start_dt, end_dt)
    days = total_minutes // MINUTES_PER_DAY
    rem_after_days = total_minutes % MINUTES_PER_DAY
    hours = rem_after_days // MINUTES_PER_HOUR
    minutes = rem_after_days % MINUTES_PER_HOUR

    line_items: List[Dict[str, Any]] = []

    # 1. תעריף בסיס — ימים מלאים (כפוף לתקרת max_daily_rate ליום)
    full_day_by_hour = _round_money(rate_per_hour * HOURS_PER_DAY)
    effective_daily_rate = min(full_day_by_hour, max_daily_rate)
    if days > 0:
        cap_note = (
            f"חושב לפי תקרה יומית של {max_daily_rate:.2f} ₪ ליום"
            if full_day_by_hour > max_daily_rate
            else None
        )
        line_items.append(
            _build_line_item(
                code="base_days",
                label="תעריף בסיס — ימים מלאים",
                quantity=days,
                unit_price=effective_daily_rate,
                amount=_round_money(effective_daily_rate * Decimal(days)),
                note=cap_note,
            )
        )

    # 2. תעריף בסיס — יתרת שעות ודקות (עם התאמת תקרה יומית אם עוברים את max_daily_rate)
    partial_hours_amount = _round_money(rate_per_hour * Decimal(hours))
    partial_minutes_amount = _round_money(rate_per_minute * Decimal(minutes))
    partial_raw_total = partial_hours_amount + partial_minutes_amount

    if hours > 0:
        line_items.append(
            _build_line_item(
                code="base_hours",
                label="תעריף בסיס — שעות",
                quantity=hours,
                unit_price=rate_per_hour,
                amount=partial_hours_amount,
            )
        )

    if minutes > 0:
        line_items.append(
            _build_line_item(
                code="base_minutes",
                label="תעריף בסיס — דקות",
                quantity=minutes,
                unit_price=rate_per_minute,
                amount=partial_minutes_amount,
            )
        )

    if partial_raw_total > max_daily_rate:
        line_items.append(
            _build_line_item(
                code="daily_cap_adjustment",
                label="התאמת תקרת תעריף יומי מקסימלי",
                amount=_round_money(max_daily_rate - partial_raw_total),
                note=f"מוגבל לתקרה יומית של {max_daily_rate:.2f} ₪",
            )
        )

    # 3. אומדן קילומטראז' (0 כברירת מחדל לפני תחילת הנסיעה)
    distance_amount = _round_money(km_value * rate_per_km)
    if distance_amount > 0:
        line_items.append(
            _build_line_item(
                code="distance_charge",
                label='חיוב משוער לק"מ',
                amount=distance_amount,
                unit_price=rate_per_km,
                note=f"{km_value} ק\"מ × {rate_per_km:.2f} ₪",
            )
        )

    # 4. תוספת / הנחת פרופיל נהג
    line_items.append(
        _build_line_item(
            code="driver_profile_adjustment",
            label="תוספת / הנחת פרופיל נהג",
            amount=driver_adj,
            note="ללא שינוי כרגע" if driver_adj == Decimal("0.00") else None,
        )
    )

    # 5. תוספת / הנחת זמנים מיוחדים (סופ"ש / חגים / שעות שיא)
    line_items.append(
        _build_line_item(
            code="special_time_adjustment",
            label="תוספת / הנחת זמנים מיוחדים",
            amount=special_time_adj,
            note="ללא שינוי כרגע" if special_time_adj == Decimal("0.00") else None,
        )
    )

    # 6. תוספות מיוחדות (אם יש)
    extras_list = list(extras or ())
    if extras_list:
        for idx, extra in enumerate(extras_list, start=1):
            extra_label = str(extra.get("label") or f"תוספת מיוחדת {idx}").strip()
            extra_code = str(extra.get("code") or f"extra_{idx}").strip()
            extra_amount = _round_money(_to_decimal(extra.get("amount"), extra_code))
            line_items.append(
                _build_line_item(
                    code=extra_code,
                    label=extra_label,
                    amount=extra_amount,
                    note=extra.get("note"),
                )
            )
    else:
        line_items.append(
            _build_line_item(
                code="extras",
                label="תוספות מיוחדות",
                amount=Decimal("0.00"),
                note="לא נבחרו תוספות מיוחדות",
            )
        )

    # סיכום ביניים לפני מע"מ (נשמר אי-שלילי)
    pre_vat_sum = sum((item["amount"] for item in line_items), Decimal("0.00"))
    subtotal_before_vat = _round_money(pre_vat_sum)
    if subtotal_before_vat < Decimal("0.00"):
        line_items.append(
            _build_line_item(
                code="minimum_floor_adjustment",
                label="התאמת סכום מינימום לאפס",
                amount=_round_money(-subtotal_before_vat),
            )
        )
        subtotal_before_vat = Decimal("0.00")

    # 7. מע"מ (18%)
    vat_amount = _round_money(subtotal_before_vat * VAT_RATE)
    line_items.append(
        _build_line_item(
            code="vat",
            label='מע"מ (18%)',
            amount=vat_amount,
        )
    )

    # סכום סופי — סכום מדויק של כל שורות ה-line_items
    total_amount = _round_money(sum((item["amount"] for item in line_items), Decimal("0.00")))

    return {
        "currency": CURRENCY,
        "start_datetime": start_dt.isoformat(),
        "end_datetime": end_dt.isoformat(),
        "duration": {
            "total_minutes": total_minutes,
            "days": days,
            "hours": hours,
            "minutes": minutes,
        },
        "rates": {
            "rate_per_minute": rate_per_minute,
            "rate_per_hour": rate_per_hour,
            "max_daily_rate": max_daily_rate,
            "rate_per_km": rate_per_km,
        },
        "line_items": line_items,
        "subtotal_before_vat": subtotal_before_vat,
        "vat_rate": VAT_RATE,
        "vat_amount": vat_amount,
        "total_amount": total_amount,
    }


def breakdown_to_json_dict(breakdown: Dict[str, Any]) -> Dict[str, Any]:
    """ממיר ערכי Decimal במילון הפירוט למחרוזות עשרוניות מדויקות (או מספרים) עבור אחסון JSONB ב-PostgreSQL."""
    def _convert(value: Any) -> Any:
        if isinstance(value, Decimal):
            return str(value)
        if isinstance(value, list):
            return [_convert(item) for item in value]
        if isinstance(value, dict):
            return {k: _convert(v) for k, v in value.items()}
        return value

    return _convert(breakdown)


def get_price_breakdown_for_vehicle(
    supabase: Client,
    vehicle_id: str,
    start_datetime: datetime,
    end_datetime: datetime,
) -> Dict[str, Any]:
    """שולף את הרכב ותעריפי הקטגוריה שלו מ-Supabase ומחשב פירוט מחיר מלא."""
    vehicle_result = (
        supabase.table(VEHICLES_TABLE_NAME)
        .select("id, category_id")
        .eq("id", vehicle_id)
        .limit(1)
        .execute()
    )
    if not vehicle_result.data:
        raise VehicleNotFoundError("הרכב המבוקש לא נמצא במערכת")

    vehicle = vehicle_result.data[0]
    category_id = vehicle.get("category_id")
    if not category_id:
        raise CategoryNotFoundError("לרכב לא משויכת קטגוריית תעריפים")

    category_result = (
        supabase.table(CATEGORIES_TABLE_NAME)
        .select("id, name, rate_per_minute, rate_per_hour, max_daily_rate, rate_per_km")
        .eq("id", str(category_id))
        .limit(1)
        .execute()
    )
    if not category_result.data:
        raise CategoryNotFoundError("קטגוריית הרכב המשויכת לא נמצאה במערכת")

    category = category_result.data[0]
    breakdown = calculate_price_breakdown(
        rates=category,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
    )
    return {
        "vehicle_id": str(vehicle["id"]),
        "category_id": str(category["id"]),
        "category_name": category.get("name"),
        **breakdown,
    }
