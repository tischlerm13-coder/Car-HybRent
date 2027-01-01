from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict, model_validator
from supabase import Client

from services.driver_license_service import (
    DEMO_LICENSE_SCENARIOS,
    InvalidLicenseDateError,
    LicenseScenario,
    UPLOADED_LICENSE_SCENARIOS,
    evaluate_license_expiration,
    get_jerusalem_today,
    parse_license_date,
    resolve_scenario_expiry_date,
)
from services.eligibility_service import sync_rental_eligibility


def _handle_supabase_error(exc: APIError, table_name: str = "driver_licenses") -> HTTPException:
    message = str(exc)
    if table_name in message and (
        "does not exist" in message
        or "Could not find the table" in message
        or "PGRST205" in message
        or "42P01" in message
    ):
        sql_hint = (
            "server/sql/create_driver_license_uploads.sql"
            if table_name == "driver_license_uploads"
            else "קובץ ה-SQL המצורף"
        )
        return HTTPException(
            status_code=503,
            detail=f"טבלת {table_name} עדיין לא נוצרה ב-Supabase. יש להריץ את {sql_hint}.",
        )
    if "42501" in message or f"permission denied for table {table_name}" in message:
        return HTTPException(
            status_code=503,
            detail=f"חסרות הרשאות PostgreSQL עבור service_role על טבלת {table_name}. יש להריץ GRANT ב-Supabase SQL Editor.",
        )
    return HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים")


class DriverLicenseVerifyRequest(BaseModel):
    # extra="forbid" מונע שליחת user_id או שדות לא מורשים מהלקוח
    model_config = ConfigDict(extra="forbid")

    scenario: LicenseScenario
    expiry_date: Optional[str] = None

    @model_validator(mode="after")
    def validate_scenario_payload(self):
        # בתרחישי הדגמה אסור ללקוח לספק expiry_date שרירותי
        if self.scenario in DEMO_LICENSE_SCENARIOS and self.expiry_date is not None:
            raise ValueError("לא ניתן לשלוח תאריך תפוגה שרירותי עבור תרחיש הדגמה")
        return self


def create_driver_licenses_router(supabase: Client, get_current_user) -> APIRouter:
    router = APIRouter(prefix="/api/driver-licenses", tags=["driver-licenses"])

    @router.post("/verify")
    def verify_driver_license(
        payload: DriverLicenseVerifyRequest,
        current_user: dict = Depends(get_current_user),
    ):
        today = get_jerusalem_today()
        user_id = current_user["id"]
        is_demo = payload.scenario in DEMO_LICENSE_SCENARIOS
        document_status: Optional[str] = None

        if payload.scenario in UPLOADED_LICENSE_SCENARIOS:
            # 1. אימות קיום העלאת רישיון עבור המשתמש (ללא שינוי הסטטוס המנהלי שלו)
            try:
                upload_res = (
                    supabase.table("driver_license_uploads")
                    .select("status")
                    .eq("user_id", user_id)
                    .limit(1)
                    .execute()
                )
            except APIError as exc:
                raise _handle_supabase_error(exc, table_name="driver_license_uploads") from exc

            if not upload_res.data:
                raise HTTPException(
                    status_code=404,
                    detail="לא נמצא רישיון נהיגה שהועלה עבור המשתמש. יש להעלות רישיון לפני אימות תאריך התפוגה.",
                )
            document_status = upload_res.data[0].get("status")

            # 2. אימות תאריך התפוגה שאושר או הוזן ידנית בצד השרת
            try:
                expiry_date = parse_license_date(payload.expiry_date)
                evaluation = evaluate_license_expiration(expiry_date, today=today, is_demo=False)
            except InvalidLicenseDateError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        else:
            try:
                expiry_date = resolve_scenario_expiry_date(payload.scenario, today=today)
                evaluation = evaluate_license_expiration(expiry_date, today=today, is_demo=True)
            except InvalidLicenseDateError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            # שמירת רשומה חדשה בכל בדיקה לשמירת היסטוריית בדיקות מלאה
            insert_data = {
                "user_id": user_id,
                "scenario": payload.scenario.value,
                "expiry_date": evaluation["expiry_date"].isoformat(),
                "status": evaluation["status"],
                "can_proceed": evaluation["can_proceed"],
            }
            created = supabase.table("driver_licenses").insert(insert_data).execute()
            saved_row = created.data[0]
            # הערכת זכאות והפקת התראה מנותקות מהנתיב עצמו, ושומרות על הפרדה מאישור מנהלי למסמך
            sync_rental_eligibility(supabase, user_id)

            response = {
                "verification_id": saved_row["id"],
                "scenario": saved_row["scenario"],
                "expiry_date": saved_row["expiry_date"],
                "status": saved_row["status"],
                "message": evaluation["message"],
                "can_proceed": saved_row["can_proceed"],
                "checked_at": saved_row["checked_at"],
            }
            if not is_demo and document_status is not None:
                response["document_status"] = document_status
            return response
        except APIError as exc:
            raise _handle_supabase_error(exc, table_name="driver_licenses") from exc

    return router
