from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict
from supabase import Client

from services.pricing_service import (
    CategoryNotFoundError,
    InvalidPricingDataError,
    InvalidPricingRangeError,
    VehicleNotFoundError,
    breakdown_to_json_dict,
    get_price_breakdown_for_vehicle,
)
from services.reservation_availability_service import (
    RESERVATIONS_TABLE_NAME,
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

RESERVATION_SELECT_COLUMNS = (
    "id, user_id, vehicle_id, pickup_branch_id, return_branch_id, "
    "start_datetime, end_datetime, status, pricing_breakdown, "
    "estimated_total, terms_accepted, terms_accepted_at, created_at"
)


def _validate_uuid(value: str, label: str = "ההזמנה") -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"מזהה {label} אינו תקין") from exc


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
        code in {"42703", "PGRST204"}
        and (
            "pricing_breakdown" in message_lower
            or "estimated_total" in message_lower
            or "terms_accepted" in message_lower
        )
    ):
        return HTTPException(
            status_code=503,
            detail="עמודות התמחור/אישור תנאים עדיין לא נוספו לטבלת reservations. יש להריץ את server/sql/alter_reservations_add_pricing_and_terms.sql.",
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
            ("vehicle_categories", "server/sql/create_vehicle_categories.sql"),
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
            detail="חסרות הרשאות PostgreSQL עבור service_role על טבלאות השריון/סניפים/רכבים/קטגוריות. יש להריץ GRANT ב-Supabase SQL Editor.",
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


class PriceBreakdownRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vehicle_id: UUID
    start_datetime: datetime
    end_datetime: datetime


class DurationBreakdownResponse(BaseModel):
    total_minutes: int
    days: int
    hours: int
    minutes: int


class CategoryRatesResponse(BaseModel):
    rate_per_minute: Decimal
    rate_per_hour: Decimal
    max_daily_rate: Decimal
    rate_per_km: Decimal


class PriceLineItemResponse(BaseModel):
    code: str
    label: str
    amount: Decimal
    quantity: Optional[int] = None
    unit_price: Optional[Decimal] = None
    note: Optional[str] = None


class PriceBreakdownResponse(BaseModel):
    vehicle_id: UUID
    category_id: UUID
    category_name: Optional[str] = None
    currency: str
    start_datetime: str
    end_datetime: str
    duration: DurationBreakdownResponse
    rates: CategoryRatesResponse
    line_items: List[PriceLineItemResponse]
    subtotal_before_vat: Decimal
    vat_rate: Decimal
    vat_amount: Decimal
    total_amount: Decimal


class ConfirmTermsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms_accepted: bool


class ReservationRecordResponse(BaseModel):
    id: UUID
    user_id: int
    vehicle_id: UUID
    pickup_branch_id: UUID
    return_branch_id: UUID
    start_datetime: datetime
    end_datetime: datetime
    status: str
    pricing_breakdown: Optional[Dict[str, Any]] = None
    estimated_total: Optional[Decimal] = None
    terms_accepted: bool = False
    terms_accepted_at: Optional[datetime] = None
    created_at: datetime


class ReservationCreateResponse(BaseModel):
    message: str
    reservation: ReservationRecordResponse


class ConfirmTermsResponse(BaseModel):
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

    @router.post("/price-breakdown", response_model=PriceBreakdownResponse)
    def get_price_breakdown(
        payload: PriceBreakdownRequest,
        current_user: dict = Depends(get_current_user),
    ):
        try:
            return get_price_breakdown_for_vehicle(
                supabase=supabase,
                vehicle_id=str(payload.vehicle_id),
                start_datetime=payload.start_datetime,
                end_datetime=payload.end_datetime,
            )
        except (InvalidPricingRangeError, InvalidPricingDataError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (VehicleNotFoundError, CategoryNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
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

    @router.post("/{reservation_id}/confirm-terms", response_model=ConfirmTermsResponse)
    def confirm_pricing_terms(
        reservation_id: str,
        payload: ConfirmTermsRequest,
        current_user: dict = Depends(get_current_user),
    ):
        reservation_uuid = _validate_uuid(reservation_id, "ההזמנה")

        if payload.terms_accepted is not True:
            raise HTTPException(
                status_code=400,
                detail="יש לאשר את תנאי התמחור לפני מעבר לחיוב או לפתיחת הרכב",
            )

        try:
            existing_result = (
                supabase.table(RESERVATIONS_TABLE_NAME)
                .select(RESERVATION_SELECT_COLUMNS)
                .eq("id", reservation_uuid)
                .limit(1)
                .execute()
            )
            if not existing_result.data:
                raise HTTPException(status_code=404, detail="ההזמנה המבוקשת לא נמצאה במערכת")

            reservation = existing_result.data[0]
            if reservation.get("user_id") != current_user["id"]:
                raise HTTPException(
                    status_code=403,
                    detail="אין הרשאה לאשר תנאים עבור הזמנה זו",
                )

            breakdown = get_price_breakdown_for_vehicle(
                supabase=supabase,
                vehicle_id=str(reservation["vehicle_id"]),
                start_datetime=datetime.fromisoformat(
                    str(reservation["start_datetime"]).replace("Z", "+00:00")
                ),
                end_datetime=datetime.fromisoformat(
                    str(reservation["end_datetime"]).replace("Z", "+00:00")
                ),
            )

            updates = {
                "terms_accepted": True,
                "terms_accepted_at": datetime.now(timezone.utc).isoformat(),
                "pricing_breakdown": breakdown_to_json_dict(breakdown),
                "estimated_total": str(breakdown["total_amount"]),
            }

            updated_result = (
                supabase.table(RESERVATIONS_TABLE_NAME)
                .update(updates)
                .eq("id", reservation_uuid)
                .eq("user_id", current_user["id"])
                .execute()
            )
            if not updated_result.data:
                raise HTTPException(status_code=404, detail="ההזמנה המבוקשת לא נמצאה במערכת")

            return {
                "message": "תנאי התמחור אושרו בהצלחה",
                "reservation": updated_result.data[0],
            }
        except (InvalidPricingRangeError, InvalidPricingDataError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (VehicleNotFoundError, CategoryNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    return router
