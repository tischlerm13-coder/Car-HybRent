import logging
from typing import Any, Dict, Optional

from supabase import Client

from services.driver_license_service import UPLOADED_LICENSE_SCENARIOS
from services.notification_service import (
    create_initial_eligibility_notification,
    deactivate_initial_eligibility_notifications,
)

logger = logging.getLogger(__name__)

UPLOADED_SCENARIO_VALUES = frozenset(s.value for s in UPLOADED_LICENSE_SCENARIOS)


def _has_valid_driver_license_check(check_row: Optional[Dict[str, Any]]) -> bool:
    """בודק האם רשומת בדיקת רישיון הנהיגה עברה בהצלחה."""
    return bool(check_row and check_row.get("can_proceed") is True)


def _is_uploaded_document_approved(supabase: Client, user_id: int) -> bool:
    """בודק האם מסמך רישיון הנהיגה שהועלה עבור המשתמש אושר מנהלית."""
    upload_res = (
        supabase.table("driver_license_uploads")
        .select("status")
        .eq("user_id", user_id)
        .limit(1)
        .execute()
    )
    rows = upload_res.data or []
    return bool(rows and rows[0].get("status") == "approved")


def _is_check_eligible(
    supabase: Client,
    user_id: int,
    check_row: Optional[Dict[str, Any]],
    cached_upload_approved: Optional[bool],
) -> tuple[bool, Optional[bool]]:
    """
    בודק האם רשומת אימות מעניקה זכאות.
    עבור תרחישים מבוססי העלאה (UPLOADED_CONFIRMED / MANUAL_CONFIRMED),
    תאריך תקין אינו מספיק לבדו — נדרש גם אישור מנהלי למסמך שהועלה.
    """
    if not _has_valid_driver_license_check(check_row):
        return False, cached_upload_approved

    if check_row and check_row.get("scenario") in UPLOADED_SCENARIO_VALUES:
        if cached_upload_approved is None:
            cached_upload_approved = _is_uploaded_document_approved(supabase, user_id)
        return cached_upload_approved, cached_upload_approved

    return True, cached_upload_approved


def evaluate_initial_rental_eligibility(supabase: Client, user_id: int) -> Dict[str, Any]:
    """
    מעריך את זכאות הלקוח להמשיך לתהליך השכרת רכב על בסיס הבדיקות הקיימות במערכת.

    עבור תרחישי העלאת רישיון (UPLOADED_CONFIRMED / MANUAL_CONFIRMED), נשמרת הפרדה מוחלטת
    בין תוקף התאריך שאישר המשתמש לבין אישור מנהלי של המסמך (status == 'approved').
    תרחישי ההדגמה הקיימים ממשיכים לעבוד לפי לוגיקת בדיקת תאריך התפוגה בלבד.
    """
    license_checks = (
        supabase.table("driver_licenses")
        .select("can_proceed, status, scenario, checked_at")
        .eq("user_id", user_id)
        .order("checked_at", desc=True)
        .limit(2)
        .execute()
    )
    rows = license_checks.data or []
    latest_check = rows[0] if len(rows) >= 1 else None
    previous_check = rows[1] if len(rows) >= 2 else None

    is_currently_eligible, upload_approved = _is_check_eligible(
        supabase, user_id, latest_check, None
    )
    was_previously_eligible, _ = _is_check_eligible(
        supabase, user_id, previous_check, upload_approved
    )

    criteria = ["driver_license_expiration"]
    if latest_check and latest_check.get("scenario") in UPLOADED_SCENARIO_VALUES:
        criteria.append("driver_license_document_approval")

    return {
        "is_eligible": is_currently_eligible,
        "became_eligible": is_currently_eligible and not was_previously_eligible,
        "criteria_evaluated": criteria,
    }


def sync_rental_eligibility(
    supabase: Client,
    user_id: int,
    process_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    מעדכן את סטטוס הזכאות ויוצר התראה כשהלקוח הופך זכאי להמשיך לשלב הבא.

    אם יצירת ההתראה נכשלת (למשל משום שטבלת notifications עדיין לא נוצרה או אינה זמינה זמנית),
    התקלה נרשמת בלוג ואינה מכשילה את פעולת האימות עצמה.
    """
    try:
        assessment = evaluate_initial_rental_eligibility(supabase, user_id)
        if not assessment["is_eligible"]:
            deactivate_initial_eligibility_notifications(
                supabase=supabase,
                user_id=user_id,
                process_key=process_key,
            )
            return None

        should_notify = (
            assessment["is_eligible"]
            if process_key is not None
            else assessment["became_eligible"]
        )
        if not should_notify:
            return None

        return create_initial_eligibility_notification(
            supabase=supabase,
            user_id=user_id,
            process_key=process_key,
        )
    except Exception as exc:
        logger.warning(
            "Failed to evaluate eligibility or create notification for user_id=%s: %s",
            user_id,
            type(exc).__name__,
        )
        return None
