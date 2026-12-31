from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError
from pydantic import BaseModel
from supabase import Client

TABLE_NAME = "activity_zones"
SELECT_COLUMNS = "id, name, city, description"


def _handle_supabase_error(exc: APIError) -> HTTPException:
    code = getattr(exc, "code", None)
    message = str(exc)

    if TABLE_NAME in message and (
        code in {"PGRST205", "42P01"}
        or "does not exist" in message
        or "Could not find the table" in message
        or "PGRST205" in message
        or "42P01" in message
    ):
        return HTTPException(
            status_code=503,
            detail="טבלת activity_zones עדיין לא נוצרה ב-Supabase. יש להריץ את server/sql/create_activity_zones.sql.",
        )

    if code == "42501" or "42501" in message or f"permission denied for table {TABLE_NAME}" in message:
        return HTTPException(
            status_code=503,
            detail="חסרות הרשאות PostgreSQL עבור service_role על טבלת activity_zones. יש להריץ GRANT ב-Supabase SQL Editor.",
        )

    return HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים")


class ActivityZoneResponse(BaseModel):
    id: UUID
    name: str
    city: str
    description: Optional[str] = None


def create_activity_zones_router(supabase: Client, get_current_user) -> APIRouter:
    router = APIRouter(prefix="/api/activity-zones", tags=["activity-zones"])

    @router.get("", response_model=list[ActivityZoneResponse])
    def list_active_activity_zones(current_user: dict = Depends(get_current_user)):
        try:
            result = (
                supabase.table(TABLE_NAME)
                .select(SELECT_COLUMNS)
                .eq("is_active", True)
                .order("city")
                .order("name")
                .execute()
            )
            return result.data or []
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    return router
