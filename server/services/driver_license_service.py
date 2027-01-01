from datetime import date, datetime, timedelta
from enum import Enum
import re
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

LICENSE_TIMEZONE_NAME = "Asia/Jerusalem"
ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class LicenseScenario(str, Enum):
    VALID_SAMPLE = "VALID_SAMPLE"
    EXPIRED_SAMPLE = "EXPIRED_SAMPLE"
    UPLOADED_CONFIRMED = "UPLOADED_CONFIRMED"
    MANUAL_CONFIRMED = "MANUAL_CONFIRMED"


DEMO_LICENSE_SCENARIOS = frozenset({
    LicenseScenario.VALID_SAMPLE,
    LicenseScenario.EXPIRED_SAMPLE,
})

UPLOADED_LICENSE_SCENARIOS = frozenset({
    LicenseScenario.UPLOADED_CONFIRMED,
    LicenseScenario.MANUAL_CONFIRMED,
})


class LicenseStatus(str, Enum):
    VALID = "VALID"
    EXPIRED = "EXPIRED"


class InvalidLicenseDateError(ValueError):
    """מופעל כאשר תאריך התפוגה של הרישיון חסר או בפורמט לא תקין."""


def get_jerusalem_today() -> date:
    """מחזיר את התאריך הנוכחי לפי אזור הזמן Asia/Jerusalem."""
    return datetime.now(ZoneInfo(LICENSE_TIMEZONE_NAME)).date()


def parse_license_date(value: Any) -> date:
    """
    ממיר ומאמת תאריך תפוגה בבטחה.
    מטפל בערכים חסרים, טיפוסים שגויים ומחרוזות תאריך לא תקינות.
    """
    if value is None:
        raise InvalidLicenseDateError("תאריך תפוגת הרישיון חסר")

    if isinstance(value, bool):
        raise InvalidLicenseDateError("תאריך תפוגת הרישיון אינו תקין")

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise InvalidLicenseDateError("תאריך תפוגת הרישיון חסר")
        if not ISO_DATE_PATTERN.fullmatch(cleaned):
            raise InvalidLicenseDateError("פורמט תאריך התפוגה אינו תקין (נדרש YYYY-MM-DD)")
        try:
            return date.fromisoformat(cleaned)
        except ValueError as exc:
            raise InvalidLicenseDateError("תאריך תפוגת הרישיון אינו קיים בלוח השנה") from exc

    raise InvalidLicenseDateError("תאריך תפוגת הרישיון אינו תקין")


def resolve_scenario_expiry_date(scenario: LicenseScenario, today: Optional[date] = None) -> date:
    """
    קובע בצד השרת תאריך תפוגה לדוגמה לפי התרחיש שנבחר,
    כך שהלקוח לא יוכל לספק תאריך שרירותי כדי לקבל תוצאה תקינה.
    """
    reference_date = today if today is not None else get_jerusalem_today()

    if scenario == LicenseScenario.VALID_SAMPLE:
        return reference_date + timedelta(days=365)
    if scenario == LicenseScenario.EXPIRED_SAMPLE:
        return reference_date - timedelta(days=30)

    raise ValueError("תרחיש בדיקה לא נתמך")


def evaluate_license_expiration(
    expiry_date: Any,
    today: Optional[date] = None,
    is_demo: bool = True,
) -> Dict[str, Any]:
    """
    בודק את תוקף תאריך התפוגה של רישיון הנהיגה:
    - expiry_date < today => EXPIRED
    - expiry_date == today => VALID (תקף עד סוף היום לפי Asia/Jerusalem)
    - expiry_date > today => VALID
    """
    parsed_expiry = parse_license_date(expiry_date)
    reference_date = today if today is not None else get_jerusalem_today()

    if parsed_expiry < reference_date:
        message = (
            "רישיון הנהיגה פג תוקף. בדיקה זו בודקת תאריך תפוגה במצב הדגמה בלבד ואינה מאמתת את אמיתות הרישיון."
            if is_demo
            else "תאריך התפוגה שאישרת חלף (רישיון פג תוקף). לתשומת לבך: בדיקת תוקף התאריך נפרדת מאישור מנהלי למסמך שהועלה."
        )
        return {
            "status": LicenseStatus.EXPIRED.value,
            "message": message,
            "can_proceed": False,
            "expiry_date": parsed_expiry,
        }

    message = (
        "תאריך התפוגה של רישיון הנהיגה בתוקף. בדיקה זו בודקת תאריך תפוגה במצב הדגמה בלבד ואינה מאמתת את אמיתות הרישיון."
        if is_demo
        else "תאריך התפוגה שאישרת בתוקף. לתשומת לבך: אישור התאריך אינו מהווה אישור מנהלי למסמך, והרישיון יישאר במצב ממתין לבדיקה עד לאישור מנהלי."
    )
    return {
        "status": LicenseStatus.VALID.value,
        "message": message,
        "can_proceed": True,
        "expiry_date": parsed_expiry,
    }
