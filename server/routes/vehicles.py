from datetime import datetime, timezone
import re
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict, Field, field_validator
from supabase import Client

from services.vehicle_search_service import (
    InvalidDateTimeRangeError,
    InvalidManufacturerQueryError,
    list_vehicle_manufacturers,
    search_available_vehicles_by_datetime,
    search_vehicles_by_manufacturer,
)

TABLE_NAME = "vehicles"
CATEGORIES_TABLE_NAME = "vehicle_categories"
BRANCHES_TABLE_NAME = "branches"
ACTIVITY_ZONES_TABLE_NAME = "activity_zones"
SELECT_COLUMNS = (
    "id, license_plate, make, model, year, category_id, "
    "propulsion_type, rental_model, status, home_branch_id, activity_zone_id, "
    "created_at, updated_at"
)
DEFAULT_STATUS = "preparing"
ASSIGNABLE_STATUSES = {"available", "preparing"}
MIN_YEAR = 1990
MAX_TEXT_LENGTH = 100
LICENSE_PLATE_REGEX = re.compile(r"^[0-9]{7,8}$")

PropulsionType = Literal["gasoline", "diesel", "hybrid", "plug_in_hybrid", "electric"]
RentalModel = Literal["free_floating", "station_based", "hybrid"]
VehicleStatus = Literal["preparing", "available", "rented", "maintenance", "inactive"]


def _get_max_allowed_year() -> int:
    return datetime.now(timezone.utc).year + 1


def _validate_uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="מזהה הרכב אינו תקין") from exc


def _handle_supabase_error(exc: APIError) -> HTTPException:
    code = getattr(exc, "code", None)
    message = str(exc)

    if code == "23505" or "23505" in message or "duplicate key value" in message:
        return HTTPException(
            status_code=409,
            detail="רכב עם מספר רישוי זה כבר קיים במערכת",
        )

    if code == "23503" or "23503" in message or "foreign key constraint" in message:
        if "home_branch_id" in message or BRANCHES_TABLE_NAME in message:
            return HTTPException(
                status_code=404,
                detail="תחנת האם שנבחרה לא נמצאה במערכת",
            )
        if "activity_zone_id" in message or ACTIVITY_ZONES_TABLE_NAME in message:
            return HTTPException(
                status_code=404,
                detail="אזור הפעילות שנבחר לא נמצא במערכת",
            )
        return HTTPException(
            status_code=404,
            detail="קטגוריית הרכב שנבחרה לא נמצאה במערכת",
        )

    if code == "23514" or "23514" in message or "chk_vehicles_location_assignment_by_rental_model" in message:
        return HTTPException(
            status_code=422,
            detail="שיוך תחנת אם / אזור פעילות אינו תואם למודל ההשכרה של הרכב",
        )

    if (
        code in {"42703", "PGRST204"}
        or "home_branch_id" in message
        or "activity_zone_id" in message
    ) and ("does not exist" in message or "Could not find" in message or code in {"42703", "PGRST204"}):
        return HTTPException(
            status_code=503,
            detail="עמודות השיוך home_branch_id/activity_zone_id עדיין לא נוספו לטבלת vehicles. יש להריץ את server/sql/alter_vehicles_add_location_assignment.sql.",
        )

    if (
        code in {"PGRST205", "42P01"}
        or "does not exist" in message
        or "Could not find the table" in message
        or "PGRST205" in message
        or "42P01" in message
    ):
        if "reservations" in message and TABLE_NAME not in message:
            return HTTPException(
                status_code=503,
                detail="טבלת reservations עדיין לא נוצרה ב-Supabase. יש להריץ את server/sql/create_reservations.sql.",
            )
        if BRANCHES_TABLE_NAME in message and TABLE_NAME not in message:
            return HTTPException(
                status_code=503,
                detail="טבלת branches עדיין לא נוצרה ב-Supabase. יש להריץ את server/sql/create_branches.sql.",
            )
        if ACTIVITY_ZONES_TABLE_NAME in message and TABLE_NAME not in message:
            return HTTPException(
                status_code=503,
                detail="טבלת activity_zones עדיין לא נוצרה ב-Supabase. יש להריץ את server/sql/create_activity_zones.sql.",
            )
        if CATEGORIES_TABLE_NAME in message and TABLE_NAME not in message:
            return HTTPException(
                status_code=503,
                detail="טבלת vehicle_categories עדיין לא נוצרה ב-Supabase. יש להריץ את server/sql/create_vehicle_categories.sql.",
            )
        return HTTPException(
            status_code=503,
            detail="טבלת vehicles עדיין לא נוצרה ב-Supabase. יש להריץ את server/sql/create_vehicles.sql.",
        )

    if code == "42501" or "42501" in message or "permission denied for table" in message:
        return HTTPException(
            status_code=503,
            detail="חסרות הרשאות PostgreSQL עבור service_role על טבלאות הרכבים/קטגוריות/סניפים/אזורים. יש לוודא שמפתח השרת הוא service_role ולהריץ GRANT ב-Supabase SQL Editor.",
        )

    return HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים")


def _ensure_active_branch(supabase: Client, branch_id: str) -> None:
    result = (
        supabase.table(BRANCHES_TABLE_NAME)
        .select("id, is_active")
        .eq("id", branch_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(
            status_code=404,
            detail="תחנת האם שנבחרה לא נמצאה במערכת",
        )
    if not result.data[0].get("is_active"):
        raise HTTPException(
            status_code=400,
            detail="תחנת האם שנבחרה אינה פעילה ולא ניתן לשייך אליה רכב",
        )


def _ensure_active_activity_zone(supabase: Client, zone_id: str) -> None:
    result = (
        supabase.table(ACTIVITY_ZONES_TABLE_NAME)
        .select("id, is_active")
        .eq("id", zone_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(
            status_code=404,
            detail="אזור הפעילות שנבחר לא נמצא במערכת",
        )
    if not result.data[0].get("is_active"):
        raise HTTPException(
            status_code=400,
            detail="אזור הפעילות שנבחר אינו פעיל ולא ניתן לשייך אליו רכב",
        )


def _validate_and_resolve_assignment(
    supabase: Client,
    rental_model: str,
    home_branch_id: Optional[UUID],
    activity_zone_id: Optional[UUID],
    allow_empty: bool = False,
) -> dict:
    """מאמת התאמה בין שיוך המיקום לבין מודל ההשכרה וקיום/פעילות הסניף והאזור."""
    if allow_empty and home_branch_id is None and activity_zone_id is None:
        return {"home_branch_id": None, "activity_zone_id": None}

    if rental_model == "station_based":
        if activity_zone_id is not None:
            raise HTTPException(
                status_code=422,
                detail="לרכב במודל תחנה קבועה (station_based) לא ניתן לשייך אזור פעילות",
            )
        if home_branch_id is None:
            raise HTTPException(
                status_code=422,
                detail="לרכב במודל תחנה קבועה (station_based) חובה לבחור תחנת אם",
            )
        branch_id_str = str(home_branch_id)
        _ensure_active_branch(supabase, branch_id_str)
        return {"home_branch_id": branch_id_str, "activity_zone_id": None}

    if rental_model == "free_floating":
        if home_branch_id is not None:
            raise HTTPException(
                status_code=422,
                detail="לרכב במודל השכרת רחוב (free_floating) לא ניתן לשייך תחנת אם",
            )
        if activity_zone_id is None:
            raise HTTPException(
                status_code=422,
                detail="לרכב במודל השכרת רחוב (free_floating) חובה לבחור אזור פעילות",
            )
        zone_id_str = str(activity_zone_id)
        _ensure_active_activity_zone(supabase, zone_id_str)
        return {"home_branch_id": None, "activity_zone_id": zone_id_str}

    if rental_model == "hybrid":
        if home_branch_id is None or activity_zone_id is None:
            raise HTTPException(
                status_code=422,
                detail="לרכב במודל היברידי (hybrid) חובה לשייך גם תחנת אם וגם אזור פעילות",
            )
        branch_id_str = str(home_branch_id)
        zone_id_str = str(activity_zone_id)
        _ensure_active_branch(supabase, branch_id_str)
        _ensure_active_activity_zone(supabase, zone_id_str)
        return {"home_branch_id": branch_id_str, "activity_zone_id": zone_id_str}

    raise HTTPException(status_code=422, detail="מודל ההשכרה של הרכב אינו תקין")


class VehicleCreate(BaseModel):
    # extra="forbid" חוסם העברה של id, status, created_at, updated_at או שדות לא מורשים אחרים
    model_config = ConfigDict(extra="forbid")

    license_plate: str = Field(..., examples=["12-345-67"])
    make: str = Field(..., examples=["Toyota"])
    model: str = Field(..., examples=["Corolla Hybrid"])
    year: int = Field(..., examples=[2025])
    category_id: UUID
    propulsion_type: PropulsionType = Field(..., examples=["hybrid"])
    rental_model: RentalModel = Field(..., examples=["hybrid"])
    home_branch_id: Optional[UUID] = None
    activity_zone_id: Optional[UUID] = None

    @field_validator("license_plate", mode="before")
    @classmethod
    def validate_and_normalize_plate(cls, value):
        if not isinstance(value, str):
            raise ValueError("מספר הרישוי חייב להיות מחרוזת")
        # הסרת רווחים ומקפים בלבד (ללא מחיקת תווים אחרים כמו אותיות או נקודות)
        normalized = value.replace(" ", "").replace("-", "")
        if not LICENSE_PLATE_REGEX.fullmatch(normalized):
            raise ValueError("מספר הרישוי חייב להכיל 7 או 8 ספרות בלבד (ניתן לכלול מקפים או רווחים)")
        return normalized

    @field_validator("make", "model", mode="before")
    @classmethod
    def validate_non_empty_text(cls, value, info):
        if not isinstance(value, str):
            raise ValueError("הערך חייב להיות מחרוזת טקסט")
        cleaned = value.strip()
        field_label = "יצרן הרכב" if info.field_name == "make" else "דגם הרכב"
        if not cleaned:
            raise ValueError(f"{field_label} אינו יכול להיות ריק או להכיל רווחים בלבד")
        if len(cleaned) > MAX_TEXT_LENGTH:
            raise ValueError(f"{field_label} יכול להכיל עד {MAX_TEXT_LENGTH} תווים")
        return cleaned

    @field_validator("year", mode="before")
    @classmethod
    def validate_year(cls, value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("שנתון הרכב חייב להיות מספר שלם")
        max_year = _get_max_allowed_year()
        if value < MIN_YEAR or value > max_year:
            raise ValueError(f"שנתון הרכב חייב להיות בין {MIN_YEAR} ל-{max_year}")
        return value


class VehicleAssignmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    home_branch_id: Optional[UUID] = None
    activity_zone_id: Optional[UUID] = None


class VehicleResponse(BaseModel):
    id: UUID
    license_plate: str
    make: str
    model: str
    year: int
    category_id: UUID
    propulsion_type: PropulsionType
    rental_model: RentalModel
    status: VehicleStatus
    home_branch_id: Optional[UUID] = None
    activity_zone_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime


class ManufacturerSummaryResponse(BaseModel):
    manufacturer: str
    vehicle_count: int


def create_vehicles_router(supabase: Client, get_current_user) -> APIRouter:
    router = APIRouter(prefix="/api/vehicles", tags=["vehicles"])

    @router.get("/manufacturers", response_model=list[ManufacturerSummaryResponse])
    def get_manufacturers(current_user: dict = Depends(get_current_user)):
        try:
            return list_vehicle_manufacturers(supabase)
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.get("/search", response_model=list[VehicleResponse])
    def search_vehicles(
        manufacturer: Optional[str] = Query(
            default=None,
            description="שם יצרן לחיפוש (תומך בהתאמה חלקית ולא תלוי באותיות גדולות/קטנות)",
        ),
        current_user: dict = Depends(get_current_user),
    ):
        try:
            return search_vehicles_by_manufacturer(supabase, manufacturer)
        except InvalidManufacturerQueryError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.get("/search-by-datetime", response_model=list[VehicleResponse])
    def search_vehicles_by_datetime_route(
        start_datetime: Optional[str] = Query(
            default=None,
            description="מועד התחלת השכירות בפורמט ISO (לדוגמה 2027-01-10T10:00:00)",
        ),
        end_datetime: Optional[str] = Query(
            default=None,
            description="מועד סיום השכירות בפורמט ISO (לדוגמה 2027-01-12T14:00:00)",
        ),
        current_user: dict = Depends(get_current_user),
    ):
        try:
            return search_available_vehicles_by_datetime(
                supabase=supabase,
                start_datetime=start_datetime,
                end_datetime=end_datetime,
            )
        except InvalidDateTimeRangeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.get("", response_model=list[VehicleResponse])
    def list_vehicles(current_user: dict = Depends(get_current_user)):
        # TODO: להגביל גישת ניהול צי לתפקיד מנהל (Admin) כשמערכת התפקידים תמומש
        try:
            result = (
                supabase.table(TABLE_NAME)
                .select(SELECT_COLUMNS)
                .order("created_at", desc=True)
                .execute()
            )
            return result.data or []
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.post("", response_model=VehicleResponse, status_code=201)
    def create_vehicle(
        payload: VehicleCreate,
        current_user: dict = Depends(get_current_user),
    ):
        # TODO: להגביל קליטת רכבים לתפקיד מנהל (Admin) כשמערכת התפקידים תמומש
        try:
            # בדיקת כפילות מספר רישוי מנורמל (ספרות בלבד) לפני ההוספה
            existing_plate = (
                supabase.table(TABLE_NAME)
                .select("id")
                .eq("license_plate", payload.license_plate)
                .execute()
            )
            if existing_plate.data:
                raise HTTPException(
                    status_code=409,
                    detail=f"רכב עם מספר רישוי '{payload.license_plate}' כבר קיים במערכת",
                )

            # ודא שקטגוריית הרכב קיימת בפועל לפני ההוספה (בנוסף לתפיסת 23503 כגיבוי)
            category_id_str = str(payload.category_id)
            existing_category = (
                supabase.table(CATEGORIES_TABLE_NAME)
                .select("id")
                .eq("id", category_id_str)
                .execute()
            )
            if not existing_category.data:
                raise HTTPException(
                    status_code=404,
                    detail="קטגוריית הרכב שנבחרה לא נמצאה במערכת",
                )

            # תמיכה אופציונלית בשיוך תחנת אם / אזור פעילות בעת קליטת הרכב (בלי לשבור קריאות ללא שדות אלו)
            assignment = _validate_and_resolve_assignment(
                supabase=supabase,
                rental_model=payload.rental_model,
                home_branch_id=payload.home_branch_id,
                activity_zone_id=payload.activity_zone_id,
                allow_empty=True,
            )

            insert_data = {
                "license_plate": payload.license_plate,
                "make": payload.make,
                "model": payload.model,
                "year": payload.year,
                "category_id": category_id_str,
                "propulsion_type": payload.propulsion_type,
                "rental_model": payload.rental_model,
                "status": DEFAULT_STATUS,
                **assignment,
            }
            created = supabase.table(TABLE_NAME).insert(insert_data).execute()
            if not created.data:
                raise HTTPException(status_code=500, detail="אירעה שגיאה בקליטת הרכב")
            return created.data[0]
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.patch("/{vehicle_id}/assignment", response_model=VehicleResponse)
    def update_vehicle_assignment(
        vehicle_id: str,
        payload: VehicleAssignmentUpdate,
        current_user: dict = Depends(get_current_user),
    ):
        # TODO: להגביל שיוך ושינוי שיוך רכבים לתפקיד מנהל (Admin) כשמערכת התפקידים תמומש
        vehicle_uuid = _validate_uuid(vehicle_id)
        try:
            existing = (
                supabase.table(TABLE_NAME)
                .select(SELECT_COLUMNS)
                .eq("id", vehicle_uuid)
                .execute()
            )
            if not existing.data:
                raise HTTPException(status_code=404, detail="הרכב המבוקש לא נמצא במערכת")

            vehicle = existing.data[0]
            if vehicle.get("status") not in ASSIGNABLE_STATUSES:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"לא ניתן לבצע או לשנות שיוך לרכב בסטטוס '{vehicle.get('status')}' "
                        "(ניתן לשייך רק רכב בסטטוס 'available' או 'preparing')"
                    ),
                )

            assignment = _validate_and_resolve_assignment(
                supabase=supabase,
                rental_model=vehicle["rental_model"],
                home_branch_id=payload.home_branch_id,
                activity_zone_id=payload.activity_zone_id,
                allow_empty=False,
            )

            updated = (
                supabase.table(TABLE_NAME)
                .update(assignment)
                .eq("id", vehicle_uuid)
                .execute()
            )
            if not updated.data:
                raise HTTPException(status_code=404, detail="הרכב המבוקש לא נמצא במערכת")
            return updated.data[0]
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    return router
