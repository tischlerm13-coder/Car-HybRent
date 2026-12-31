from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict
from supabase import Client

from services.reservation_availability_service import (
    check_vehicle_availability,
    create_reservation_request,
)

REASON_TO_HTTP_STATUS = {
    "VEHICLE_NOT_FOUND": 404,
    "VEHICLE_STATUS_UNAVAILABLE": 409,
    "VEHICLE_RENTAL_MODEL_NOT_SUPPORTED": 409,
    "PICKUP_BRANCH_UNAVAILABLE": 400,
    "RETURN_BRANCH_UNAVAILABLE": 400,
    "START_IN_PAST": 400,
    "INVALID_DATE_RANGE": 400,
    "RESERVATION_CONFLICT": 409,
}


def _handle_supabase_error(exc: APIError) -> HTTPException:
    code = str(getattr(exc, "code", None) or "").upper()
    message = str(exc)
    message_lower = message.lower()

    if (
        code == "23P01"
        or "23p01" in message_lower
        or "excl_reservations_no_overlap_blocking" in message_lower
        or "exclusion constraint" in message_lower
    ):
        return HTTPException(
            status_code=409,
            detail="הרכב אינו זמין בטווח התאריכים והשעות המבוקש (נמצאה הזמנה חופפת)",
        )

    if code == "23514" or "chk_reservations_end_after_start" in message_lower:
        return HTTPException(
            status_code=400,
            detail="מועד ההחזרה חייב להיות מאוחר ממועד ההתחלה",
        )

    if (
        code in {"PGRST205", "42P01"}
        or "does not exist" in message
        or "Could not find the table" in message
        or "PGRST205" in message
        or "42P01" in message
    ):
        for table_name, sql_file in (
            ("reservations", "server/sql/create_reservations.sql"),
            ("branches", "server/sql/create_branches.sql"),
            ("vehicles", "server/sql/create_vehicles.sql"),
        ):
            if table_name in message:
                return HTTPException(
                    status_code=503,
                    detail=f"טבלת {table_name} עדיין לא נוצרה ב-Supabase. יש להריץ את {sql_file}.",
                )
        return HTTPException(
            status_code=503,
            detail="אחת מטבלאות המערכת הנדרשות עדיין לא נוצרה ב-Supabase.",
        )

    if code == "42501" or "42501" in message or "permission denied for table" in message:
        return HTTPException(
            status_code=503,
            detail="חסרות הרשאות PostgreSQL עבור service_role על טבלאות השריון/סניפים/רכבים. יש להריץ GRANT ב-Supabase SQL Editor.",
        )

    return HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים")


class AvailabilityCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vehicle_id: UUID
    pickup_branch_id: UUID
    return_branch_id: UUID
    start_datetime: datetime
    end_datetime: datetime


class AvailabilityCheckResponse(BaseModel):
    is_available: bool
    reason_code: str
    message: str
    vehicle_id: UUID
    pickup_branch_id: UUID
    return_branch_id: UUID
    start_datetime: datetime
    end_datetime: datetime


class ReservationCreateRequest(AvailabilityCheckRequest):
    pass


class ReservationRecordResponse(BaseModel):
    id: UUID
    user_id: int
    vehicle_id: UUID
    pickup_branch_id: UUID
    return_branch_id: UUID
    start_datetime: datetime
    end_datetime: datetime
    status: str
    created_at: datetime


class ReservationCreateResponse(BaseModel):
    message: str
    reservation: ReservationRecordResponse


def create_reservations_router(supabase: Client, get_current_user) -> APIRouter:
    router = APIRouter(prefix="/api/reservations", tags=["reservations"])

    @router.post("/check-availability", response_model=AvailabilityCheckResponse)
    def check_availability(
        payload: AvailabilityCheckRequest,
        current_user: dict = Depends(get_current_user),
    ):
        try:
            return check_vehicle_availability(
                supabase=supabase,
                vehicle_id=str(payload.vehicle_id),
                pickup_branch_id=str(payload.pickup_branch_id),
                return_branch_id=str(payload.return_branch_id),
                start_datetime=payload.start_datetime,
                end_datetime=payload.end_datetime,
            )
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.post("", response_model=ReservationCreateResponse, status_code=201)
    def create_reservation(
        payload: ReservationCreateRequest,
        current_user: dict = Depends(get_current_user),
    ):
        try:
            result = create_reservation_request(
                supabase=supabase,
                user_id=current_user["id"],
                vehicle_id=str(payload.vehicle_id),
                pickup_branch_id=str(payload.pickup_branch_id),
                return_branch_id=str(payload.return_branch_id),
                start_datetime=payload.start_datetime,
                end_datetime=payload.end_datetime,
            )
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

        if not result.get("created"):
            status_code = REASON_TO_HTTP_STATUS.get(result.get("reason_code"), 400)
            raise HTTPException(
                status_code=status_code,
                detail=result.get("message") or "לא ניתן ליצור בקשת שריון לרכב המבוקש",
            )

        reservation = result.get("reservation")
        if not reservation:
            raise HTTPException(status_code=500, detail="אירעה שגיאה בשמירת בקשת השריון")

        return {
            "message": "הבקשה לשריון הרכב נשמרה בהצלחה. השלמת תהליך ההזמנה עדיין בפיתוח.",
            "reservation": reservation,
        }

    return router
