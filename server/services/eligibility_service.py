import logging
from typing import Any, Dict, Optional

from supabase import Client

from services.notification_service import (
    create_initial_eligibility_notification,
    deactivate_initial_eligibility_notifications,
)

logger = logging.getLogger(__name__)


def _has_valid_driver_license_check(check_row: Optional[Dict[str, Any]]) -> bool:
    """בודק האם רשומת בדיקת רישיון הנהיגה עברה בהצלחה."""
    return bool(check_row and check_row.get("can_proceed") is True)


def evaluate_initial_rental_eligibility(supabase: Client, user_id: int) -> Dict[str, Any]:
    """
    מעריך את זכאות הלקוח להמשיך לתהליך השכרת רכב על בסיס הבדיקות הקיימות במערכת.

    מגבלת MVP מפורשת:
    נכון לשלב זה, בדיקת תוקף תאריך רישיון הנהיגה (driver_licenses) היא קריטריון הזכאות היחיד.
    בעתיד ניתן להרחיב פונקציה זו לשילוב בדיקות נוספות (אימות רישיון רשמי, בדיקת ביטוח וכו')
    ללא תלות בנתיב ה-API הספציפי שהפעיל את הבדיקה.
    """
    license_checks = (
        supabase.table("driver_licenses")
        .select("can_proceed, status, checked_at")
        .eq("user_id", user_id)
        .order("checked_at", desc=True)
        .limit(2)
        .execute()
    )
    rows = license_checks.data or []
    latest_check = rows[0] if len(rows) >= 1 else None
    previous_check = rows[1] if len(rows) >= 2 else None

    is_currently_eligible = _has_valid_driver_license_check(latest_check)
    was_previously_eligible = _has_valid_driver_license_check(previous_check)

    return {
        "is_eligible": is_currently_eligible,
        "became_eligible": is_currently_eligible and not was_previously_eligible,
        "criteria_evaluated": ["driver_license_expiration"],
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
