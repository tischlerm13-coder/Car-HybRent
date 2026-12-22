from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict, Field, field_validator
from supabase import Client

TABLE_NAME = "vehicle_categories"
SELECT_COLUMNS = (
    "id, name, rate_per_minute, rate_per_hour, max_daily_rate, rate_per_km, "
    "created_at, updated_at"
)
MAX_RATE_VALUE = Decimal("99999999.99")  # מתאים ל-NUMERIC(10, 2)


def _validate_uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="מזהה קטגוריית הרכב אינו תקין") from exc


def _escape_like(value: str) -> str:
    """מנטרל תווי wildcard של PostgreSQL LIKE לפני בדיקת כפילות לא תלוית רישיות."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _parse_and_validate_rate(value) -> float:
    """מאמת שהתעריף הוא מספר תקין >= 0, סופי, ובדיוק של עד 2 ספרות אחרי הנקודה."""
    if isinstance(value, bool) or value is None:
        raise ValueError("התעריף חייב להיות מספר תקין")

    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("התעריף חייב להיות מספר תקין") from exc

    if not dec.is_finite():
        raise ValueError("התעריף חייב להיות מספר סופי (ללא NaN או Infinity)")

    if dec < 0:
        raise ValueError("התעריף חייב להיות גדול או שווה ל-0")

    if dec > MAX_RATE_VALUE:
        raise ValueError("התעריף חורג מהטווח המותר (עד 99,999,999.99)")

    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError("ניתן להזין עד 2 ספרות אחרי הנקודה העשרונית בלבד")

    return float(dec)


def _handle_supabase_error(exc: APIError) -> HTTPException:
    code = getattr(exc, "code", None)
    message = str(exc)

    if code == "23505" or "23505" in message or "duplicate key value" in message:
        return HTTPException(status_code=409, detail="קטגוריה עם שם זה כבר קיימת במערכת")

    if code == "23503" or "23503" in message or "foreign key constraint" in message:
        return HTTPException(
            status_code=409,
            detail="לא ניתן למחוק את הקטגוריה משום שקיימים רכבים המשויכים אליה",
        )

    if TABLE_NAME in message and (
        code in {"PGRST205", "42P01"}
        or "does not exist" in message
        or "Could not find the table" in message
        or "PGRST205" in message
        or "42P01" in message
    ):
        return HTTPException(
            status_code=503,
            detail="טבלת vehicle_categories עדיין לא נוצרה ב-Supabase. יש להריץ את server/sql/create_vehicle_categories.sql.",
        )

    if code == "42501" or "42501" in message or f"permission denied for table {TABLE_NAME}" in message:
        return HTTPException(
            status_code=503,
            detail="חסרות הרשאות PostgreSQL עבור service_role על טבלת vehicle_categories. יש לוודא שמפתח השרת הוא service_role ולהריץ GRANT ב-Supabase SQL Editor.",
        )

    return HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים")


class VehicleCategoryBase(BaseModel):
    # extra="forbid" חוסם העברה של id, created_at, updated_at או שדות לא מורשים אחרים
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., examples=["Compact"])
    rate_per_minute: float = Field(..., ge=0, allow_inf_nan=False, examples=[1.5])
    rate_per_hour: float = Field(..., ge=0, allow_inf_nan=False, examples=[45.0])
    max_daily_rate: float = Field(..., ge=0, allow_inf_nan=False, examples=[220.0])
    rate_per_km: float = Field(..., ge=0, allow_inf_nan=False, examples=[0.85])

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("שם הקטגוריה אינו יכול להיות ריק או להכיל רווחים בלבד")
        return cleaned

    @field_validator(
        "rate_per_minute",
        "rate_per_hour",
        "max_daily_rate",
        "rate_per_km",
        mode="before",
    )
    @classmethod
    def validate_rates(cls, value) -> float:
        return _parse_and_validate_rate(value)


class VehicleCategoryCreate(VehicleCategoryBase):
    pass


class VehicleCategoryUpdate(VehicleCategoryBase):
    pass


class VehicleCategoryResponse(BaseModel):
    id: UUID
    name: str
    rate_per_minute: float
    rate_per_hour: float
    max_daily_rate: float
    rate_per_km: float
    created_at: datetime
    updated_at: datetime

    @field_validator(
        "rate_per_minute",
        "rate_per_hour",
        "max_daily_rate",
        "rate_per_km",
        mode="before",
    )
    @classmethod
    def coerce_rate_to_float(cls, value) -> float:
        return float(value)


def create_vehicle_categories_router(supabase: Client, get_current_user) -> APIRouter:
    router = APIRouter(prefix="/api/vehicle-categories", tags=["vehicle-categories"])

    def _find_duplicate_by_name(name: str, exclude_id: Optional[str] = None) -> Optional[dict]:
        query = (
            supabase.table(TABLE_NAME)
            .select("id, name")
            .ilike("name", _escape_like(name))
        )
        if exclude_id is not None:
            query = query.neq("id", exclude_id)
        result = query.execute()

        target = name.casefold()
        for row in result.data or []:
            if (row.get("name") or "").strip().casefold() == target:
                return row
        return None

    def _get_category_or_404(category_uuid: str) -> dict:
        result = (
            supabase.table(TABLE_NAME)
            .select(SELECT_COLUMNS)
            .eq("id", category_uuid)
            .execute()
        )
        if not result.data:
            raise HTTPException(status_code=404, detail="קטגוריית הרכב לא נמצאה")
        return result.data[0]

    @router.get("", response_model=list[VehicleCategoryResponse])
    def list_vehicle_categories(current_user: dict = Depends(get_current_user)):
        # TODO: אם יידרש, להבחין בין קריאת קטגוריות לכלל המשתמשים המחוברים לבין ניהול מנהל (Admin)
        try:
            result = (
                supabase.table(TABLE_NAME)
                .select(SELECT_COLUMNS)
                .order("name")
                .execute()
            )
            return result.data or []
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.get("/{category_id}", response_model=VehicleCategoryResponse)
    def get_vehicle_category(
        category_id: str,
        current_user: dict = Depends(get_current_user),
    ):
        category_uuid = _validate_uuid(category_id)
        try:
            return _get_category_or_404(category_uuid)
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.post("", response_model=VehicleCategoryResponse, status_code=201)
    def create_vehicle_category(
        payload: VehicleCategoryCreate,
        current_user: dict = Depends(get_current_user),
    ):
        # TODO: להגביל יצירת קטגוריות לתפקיד מנהל (Admin) כשמערכת התפקידים תמומש
        try:
            if _find_duplicate_by_name(payload.name) is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"קטגוריה בשם '{payload.name}' כבר קיימת במערכת",
                )

            insert_data = payload.model_dump()
            created = supabase.table(TABLE_NAME).insert(insert_data).execute()
            if not created.data:
                raise HTTPException(status_code=500, detail="אירעה שגיאה ביצירת הקטגוריה")
            return created.data[0]
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.put("/{category_id}", response_model=VehicleCategoryResponse)
    def update_vehicle_category(
        category_id: str,
        payload: VehicleCategoryUpdate,
        current_user: dict = Depends(get_current_user),
    ):
        # TODO: להגביל עדכון קטגוריות לתפקיד מנהל (Admin) כשמערכת התפקידים תמומש
        category_uuid = _validate_uuid(category_id)
        try:
            _get_category_or_404(category_uuid)

            if _find_duplicate_by_name(payload.name, exclude_id=category_uuid) is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"קטגוריה בשם '{payload.name}' כבר קיימת במערכת",
                )

            # updated_at אינו נשלח מהשרת ומתעדכן אוטומטית על ידי הטריגר במסד הנתונים
            updates = payload.model_dump()
            updated = (
                supabase.table(TABLE_NAME)
                .update(updates)
                .eq("id", category_uuid)
                .execute()
            )
            if not updated.data:
                raise HTTPException(status_code=404, detail="קטגוריית הרכב לא נמצאה")
            return updated.data[0]
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.delete("/{category_id}")
    def delete_vehicle_category(
        category_id: str,
        current_user: dict = Depends(get_current_user),
    ):
        # TODO: להגביל מחיקת קטגוריות לתפקיד מנהל (Admin) כשמערכת התפקידים תמומש
        category_uuid = _validate_uuid(category_id)
        try:
            _get_category_or_404(category_uuid)

            supabase.table(TABLE_NAME).delete().eq("id", category_uuid).execute()
            return {"message": "קטגוריית הרכב נמחקה בהצלחה"}
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    return router
