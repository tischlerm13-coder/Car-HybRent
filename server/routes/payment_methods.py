from datetime import datetime, timezone
import re
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from supabase import Client

SAFE_SELECT_COLUMNS = "id, card_last_four, card_brand, expiry_month, expiry_year, is_default, created_at"


def _normalize_expiry_year(year: int) -> int:
    """ממיר שנה דו-ספרתית (לדוגמה 28) ל-4 ספרות (2028)."""
    if 0 <= year < 100:
        return 2000 + year
    return year


def _ensure_not_expired(month: int, year: int) -> None:
    now = datetime.now(timezone.utc)
    if year < now.year or (year == now.year and month < now.month):
        raise HTTPException(status_code=400, detail="תוקף הכרטיס שצוין כבר פג")


def _validate_uuid(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="מזהה אמצעי התשלום אינו תקין") from exc


def _handle_supabase_error(exc: APIError) -> HTTPException:
    message = str(exc)
    if "payment_methods" in message and (
        "does not exist" in message or "Could not find the table" in message or "PGRST205" in message or "42P01" in message
    ):
        return HTTPException(
            status_code=503,
            detail="טבלת payment_methods עדיין לא נוצרה ב-Supabase. יש להריץ את קובץ ה-SQL המצורף.",
        )
    if "42501" in message or "permission denied for table payment_methods" in message:
        return HTTPException(
            status_code=503,
            detail="חסרות הרשאות PostgreSQL עבור service_role על טבלת payment_methods. יש להריץ GRANT ב-Supabase SQL Editor.",
        )
    return HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים")


class PaymentMethodCreate(BaseModel):
    # extra="forbid" חוסם העברה של שדות אסורים כמו card_number, cvv, user_id או provider_token
    model_config = ConfigDict(extra="forbid")

    card_last_four: str = Field(..., min_length=4, max_length=4)
    card_brand: str = Field(..., min_length=1, max_length=50)
    expiry_month: int = Field(..., ge=1, le=12)
    expiry_year: int = Field(..., ge=20, le=2100)
    is_default: bool = True

    @field_validator("card_last_four")
    @classmethod
    def validate_last_four(cls, value: str) -> str:
        if not re.fullmatch(r"\d{4}", value):
            raise ValueError("יש להזין 4 ספרות אחרונות בלבד")
        return value

    @field_validator("card_brand")
    @classmethod
    def validate_brand(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("סוג הכרטיס אינו יכול להיות ריק")
        return cleaned

    @field_validator("expiry_year")
    @classmethod
    def validate_year(cls, value: int) -> int:
        normalized = _normalize_expiry_year(value)
        if normalized < 2000 or normalized > 2100:
            raise ValueError("שנת תפוגה אינה תקינה")
        return normalized


class PaymentMethodPut(PaymentMethodCreate):
    pass


class PaymentMethodPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card_last_four: Optional[str] = Field(default=None, min_length=4, max_length=4)
    card_brand: Optional[str] = Field(default=None, min_length=1, max_length=50)
    expiry_month: Optional[int] = Field(default=None, ge=1, le=12)
    expiry_year: Optional[int] = Field(default=None, ge=20, le=2100)
    is_default: Optional[bool] = None

    @field_validator("card_last_four")
    @classmethod
    def validate_last_four(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not re.fullmatch(r"\d{4}", value):
            raise ValueError("יש להזין 4 ספרות אחרונות בלבד")
        return value

    @field_validator("card_brand")
    @classmethod
    def validate_brand(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("סוג הכרטיס אינו יכול להיות ריק")
        return cleaned

    @field_validator("expiry_year")
    @classmethod
    def validate_year(cls, value: Optional[int]) -> Optional[int]:
        if value is None:
            return None
        normalized = _normalize_expiry_year(value)
        if normalized < 2000 or normalized > 2100:
            raise ValueError("שנת תפוגה אינה תקינה")
        return normalized

    @model_validator(mode="after")
    def ensure_at_least_one_field(self):
        if (
            self.card_last_four is None
            and self.card_brand is None
            and self.expiry_month is None
            and self.expiry_year is None
            and self.is_default is None
        ):
            raise ValueError("יש לספק לפחות שדה אחד לעדכון")
        return self


def create_payment_methods_router(supabase: Client, get_current_user) -> APIRouter:
    router = APIRouter(prefix="/api/payment-methods", tags=["payment-methods"])

    def _clear_existing_defaults(user_id: int) -> None:
        supabase.table("payment_methods").update({"is_default": False}).eq("user_id", user_id).eq(
            "is_default", True
        ).execute()

    def _get_owned_record_or_403(payment_method_id: str, current_user_id: int) -> dict:
        result = (
            supabase.table("payment_methods")
            .select(f"{SAFE_SELECT_COLUMNS}, user_id")
            .eq("id", payment_method_id)
            .execute()
        )
        if not result.data:
            raise HTTPException(status_code=404, detail="אמצעי התשלום לא נמצא")

        record = result.data[0]
        if record["user_id"] != current_user_id:
            raise HTTPException(status_code=403, detail="אין הרשאה לגשת לאמצעי תשלום זה")

        return record

    @router.get("")
    def list_payment_methods(current_user: dict = Depends(get_current_user)):
        try:
            result = (
                supabase.table("payment_methods")
                .select(SAFE_SELECT_COLUMNS)
                .eq("user_id", current_user["id"])
                .order("is_default", desc=True)
                .order("created_at", desc=True)
                .execute()
            )
            return {"payment_methods": result.data or []}
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.post("", status_code=201)
    def create_payment_method(
        payload: PaymentMethodCreate,
        current_user: dict = Depends(get_current_user),
    ):
        _ensure_not_expired(payload.expiry_month, payload.expiry_year)

        try:
            existing = (
                supabase.table("payment_methods")
                .select("id")
                .eq("user_id", current_user["id"])
                .execute()
            )
            should_be_default = payload.is_default or not existing.data

            if should_be_default and existing.data:
                _clear_existing_defaults(current_user["id"])

            insert_data = {
                "user_id": current_user["id"],
                "card_last_four": payload.card_last_four,
                "card_brand": payload.card_brand,
                "expiry_month": payload.expiry_month,
                "expiry_year": payload.expiry_year,
                "provider_token": None,  # נשאר ריק עד לחיבור ספק סליקה אמיתי
                "is_default": should_be_default,
            }
            created = supabase.table("payment_methods").insert(insert_data).execute()
            row = created.data[0]
            safe_row = {k: row[k] for k in SAFE_SELECT_COLUMNS.split(", ")}
            return {
                "message": "אמצעי התשלום נשמר בהצלחה",
                "payment_method": safe_row,
            }
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    def _apply_update(
        payment_method_id: str,
        updates: dict,
        current_user_id: int,
    ) -> dict:
        method_uuid = _validate_uuid(payment_method_id)
        try:
            existing = _get_owned_record_or_403(method_uuid, current_user_id)

            final_month = updates.get("expiry_month", existing["expiry_month"])
            final_year = updates.get("expiry_year", existing["expiry_year"])
            _ensure_not_expired(final_month, final_year)

            if updates.get("is_default") is True and not existing["is_default"]:
                _clear_existing_defaults(current_user_id)

            updated = (
                supabase.table("payment_methods")
                .update(updates)
                .eq("id", method_uuid)
                .eq("user_id", current_user_id)
                .execute()
            )
            row = updated.data[0]
            safe_row = {k: row[k] for k in SAFE_SELECT_COLUMNS.split(", ")}
            return {
                "message": "אמצעי התשלום עודכן בהצלחה",
                "payment_method": safe_row,
            }
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    @router.put("/{payment_method_id}")
    def replace_payment_method(
        payment_method_id: str,
        payload: PaymentMethodPut,
        current_user: dict = Depends(get_current_user),
    ):
        updates = payload.model_dump()
        return _apply_update(payment_method_id, updates, current_user["id"])

    @router.patch("/{payment_method_id}")
    def update_payment_method(
        payment_method_id: str,
        payload: PaymentMethodPatch,
        current_user: dict = Depends(get_current_user),
    ):
        updates = payload.model_dump(exclude_none=True)
        return _apply_update(payment_method_id, updates, current_user["id"])

    @router.delete("/{payment_method_id}")
    def delete_payment_method(
        payment_method_id: str,
        current_user: dict = Depends(get_current_user),
    ):
        method_uuid = _validate_uuid(payment_method_id)
        try:
            existing = _get_owned_record_or_403(method_uuid, current_user["id"])

            (
                supabase.table("payment_methods")
                .delete()
                .eq("id", method_uuid)
                .eq("user_id", current_user["id"])
                .execute()
            )

            # אם נמחק הכרטיס המועדף, נקדם את הכרטיס החדש ביותר שנותר (אם קיים) לברירת מחדל
            if existing["is_default"]:
                remaining = (
                    supabase.table("payment_methods")
                    .select("id")
                    .eq("user_id", current_user["id"])
                    .order("created_at", desc=True)
                    .limit(1)
                    .execute()
                )
                if remaining.data:
                    (
                        supabase.table("payment_methods")
                        .update({"is_default": True})
                        .eq("id", remaining.data[0]["id"])
                        .eq("user_id", current_user["id"])
                        .execute()
                    )

            return {"message": "אמצעי התשלום נמחק בהצלחה"}
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    return router
