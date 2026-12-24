from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import HTTPException
from postgrest.exceptions import APIError
from supabase import Client

NOTIFICATION_TYPE_INITIAL_ELIGIBILITY = "INITIAL_ELIGIBILITY_PASSED"
INITIAL_ELIGIBILITY_TITLE = "בדיקת הזכאות הראשונית הושלמה"
INITIAL_ELIGIBILITY_MESSAGE = (
    "בדיקת הזכאות הראשונית הושלמה בהצלחה. ניתן להמשיך לשלב הבא בתהליך השכרת הרכב."
)
DEFAULT_NEXT_STEP_PATH = "/book-car"

SAFE_NOTIFICATION_COLUMNS = (
    "id, type, title, message, action_path, process_key, is_active, is_read, read_at, created_at"
)


def _validate_uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="מזהה ההתראה אינו תקין") from exc


def handle_notifications_supabase_error(exc: APIError) -> HTTPException:
    message = str(exc)
    if "notifications" in message and (
        "does not exist" in message
        or "Could not find the table" in message
        or "PGRST205" in message
        or "42P01" in message
    ):
        return HTTPException(
            status_code=503,
            detail="טבלת notifications עדיין לא נוצרה ב-Supabase. יש להריץ את קובץ ה-SQL המצורף.",
        )
    if "42501" in message or "permission denied for table notifications" in message:
        return HTTPException(
            status_code=503,
            detail="חסרות הרשאות PostgreSQL עבור service_role על טבלת notifications. יש להריץ GRANT ב-Supabase SQL Editor.",
        )
    return HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים")


def _is_unique_violation(exc: APIError) -> bool:
    message = str(exc)
    return "23505" in message or "duplicate key value" in message


def create_notification(
    supabase: Client,
    user_id: int,
    notification_type: str,
    title: str,
    message: str,
    action_path: Optional[str] = None,
    process_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    יוצר התראה פעילה חדשה למשתמש, עם הגנה מכפילות של התראה פעילה שלא נקראה לאותו סוג ותהליך.
    מחזיר None אם כבר קיימת התראה פעילה שלא נקראה עבור אותו (user_id, type, process_key).
    """
    existing_query = (
        supabase.table("notifications")
        .select("id")
        .eq("user_id", user_id)
        .eq("type", notification_type)
        .eq("is_active", True)
        .eq("is_read", False)
    )
    if process_key is None:
        existing_query = existing_query.is_("process_key", "null")
    else:
        existing_query = existing_query.eq("process_key", process_key)

    existing = existing_query.limit(1).execute()
    if existing.data:
        return None

    insert_data = {
        "user_id": user_id,
        "type": notification_type,
        "title": title,
        "message": message,
        "action_path": action_path,
        "process_key": process_key,
        "is_active": True,
        "is_read": False,
    }

    try:
        created = supabase.table("notifications").insert(insert_data).execute()
        return created.data[0] if created.data else None
    except APIError as exc:
        if _is_unique_violation(exc):
            # מרוץ מקבילי מול האינדקס החלקי: התראה פעילה שלא נקראה כבר קיימת
            return None
        raise


def deactivate_notifications(
    supabase: Client,
    user_id: int,
    notification_type: str,
    process_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    מסמן התראות פעילות קודמות כלא פעילות (is_active = False) מבלי למחוק אותן מההיסטוריה.
    פועל הן על התראות שנקראו והן על התראות שלא נקראו.
    """
    query = (
        supabase.table("notifications")
        .update({"is_active": False})
        .eq("user_id", user_id)
        .eq("type", notification_type)
        .eq("is_active", True)
    )
    if process_key is not None:
        query = query.eq("process_key", process_key)

    updated = query.execute()
    return updated.data or []


def deactivate_initial_eligibility_notifications(
    supabase: Client,
    user_id: int,
    process_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """מסמן את כל התראות הזכאות הראשונית הפעילות של המשתמש כלא פעילות."""
    return deactivate_notifications(
        supabase=supabase,
        user_id=user_id,
        notification_type=NOTIFICATION_TYPE_INITIAL_ELIGIBILITY,
        process_key=process_key,
    )


def create_initial_eligibility_notification(
    supabase: Client,
    user_id: int,
    process_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """יוצר התראת השלמת בדיקת זכאות ראשונית עבור המשתמש."""
    return create_notification(
        supabase=supabase,
        user_id=user_id,
        notification_type=NOTIFICATION_TYPE_INITIAL_ELIGIBILITY,
        title=INITIAL_ELIGIBILITY_TITLE,
        message=INITIAL_ELIGIBILITY_MESSAGE,
        action_path=DEFAULT_NEXT_STEP_PATH,
        process_key=process_key,
    )


def list_user_notifications(supabase: Client, user_id: int) -> Dict[str, Any]:
    """שולף רק התראות פעילות של המשתמש המחובר ואת מספר ההתראות הפעילות שלא נקראו."""
    try:
        result = (
            supabase.table("notifications")
            .select(SAFE_NOTIFICATION_COLUMNS)
            .eq("user_id", user_id)
            .eq("is_active", True)
            .order("created_at", desc=True)
            .execute()
        )
        rows: List[Dict[str, Any]] = result.data or []
        unread_count = sum(
            1 for row in rows if row.get("is_active", True) and not row.get("is_read")
        )
        return {
            "notifications": rows,
            "unread_count": unread_count,
        }
    except APIError as exc:
        raise handle_notifications_supabase_error(exc) from exc


def mark_notification_as_read(
    supabase: Client,
    user_id: int,
    notification_id: str,
) -> Dict[str, Any]:
    """
    מסמן התראה פעילה של המשתמש המחובר כנקראה.
    אם ההתראה אינה קיימת, אינה פעילה או שייכת למשתמש אחר, מחזיר 404 כדי לא לחשוף קיום של רשומות זרות.
    """
    notification_uuid = _validate_uuid(notification_id)
    try:
        existing = (
            supabase.table("notifications")
            .select(SAFE_NOTIFICATION_COLUMNS)
            .eq("id", notification_uuid)
            .eq("user_id", user_id)
            .eq("is_active", True)
            .execute()
        )
        if not existing.data:
            raise HTTPException(status_code=404, detail="ההתראה לא נמצאה")

        current = existing.data[0]
        if not current.get("is_read"):
            read_timestamp = datetime.now(timezone.utc).isoformat()
            updated = (
                supabase.table("notifications")
                .update({"is_read": True, "read_at": read_timestamp})
                .eq("id", notification_uuid)
                .eq("user_id", user_id)
                .eq("is_active", True)
                .execute()
            )
            if updated.data:
                current = updated.data[0]

        unread_result = (
            supabase.table("notifications")
            .select("id")
            .eq("user_id", user_id)
            .eq("is_active", True)
            .eq("is_read", False)
            .execute()
        )
        unread_count = len(unread_result.data or [])

        return {
            "notification": current,
            "unread_count": unread_count,
        }
    except APIError as exc:
        raise handle_notifications_supabase_error(exc) from exc
