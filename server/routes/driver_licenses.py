from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict
from supabase import Client

from services.driver_license_service import (
    InvalidLicenseDateError,
    LicenseScenario,
    evaluate_license_expiration,
    get_jerusalem_today,
    resolve_scenario_expiry_date,
)
from services.eligibility_service import sync_rental_eligibility


def _handle_supabase_error(exc: APIError) -> HTTPException:
    message = str(exc)
    if "driver_licenses" in message and (
        "does not exist" in message
        or "Could not find the table" in message
        or "PGRST205" in message
        or "42P01" in message
    ):
        return HTTPException(
            status_code=503,
            detail="טבלת driver_licenses עדיין לא נוצרה ב-Supabase. יש להריץ את קובץ ה-SQL המצורף.",
        )
    if "42501" in message or "permission denied for table driver_licenses" in message:
        return HTTPException(
            status_code=503,
            detail="חסרות הרשאות PostgreSQL עבור service_role על טבלת driver_licenses. יש להריץ GRANT ב-Supabase SQL Editor.",
        )
    return HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים")


class DriverLicenseVerifyRequest(BaseModel):
    # extra="forbid" מונע שליחת expiry_date שרירותי, user_id או שדות לא מורשים מהלקוח
    model_config = ConfigDict(extra="forbid")

    scenario: LicenseScenario


def create_driver_licenses_router(supabase: Client, get_current_user) -> APIRouter:
    router = APIRouter(prefix="/api/driver-licenses", tags=["driver-licenses"])

    @router.post("/verify")
    def verify_driver_license(
        payload: DriverLicenseVerifyRequest,
        current_user: dict = Depends(get_current_user),
    ):
        today = get_jerusalem_today()

        try:
            expiry_date = resolve_scenario_expiry_date(payload.scenario, today=today)
            evaluation = evaluate_license_expiration(expiry_date, today=today)
        except InvalidLicenseDateError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            # שמירת רשומה חדשה בכל בדיקה לשמירת היסטוריית בדיקות מלאה
            insert_data = {
                "user_id": current_user["id"],
                "scenario": payload.scenario.value,
                "expiry_date": evaluation["expiry_date"].isoformat(),
                "status": evaluation["status"],
                "can_proceed": evaluation["can_proceed"],
            }
            created = supabase.table("driver_licenses").insert(insert_data).execute()
            saved_row = created.data[0]
            # הערכת זכאות והפקת התראה מנותקות מהנתיב עצמו, ואינן מכשילות את בדיקת הרישיון במקרה של תקלת התראות
            sync_rental_eligibility(supabase, current_user["id"])
            return {
                "verification_id": saved_row["id"],
                "scenario": saved_row["scenario"],
                "expiry_date": saved_row["expiry_date"],
                "status": saved_row["status"],
                "message": evaluation["message"],
                "can_proceed": saved_row["can_proceed"],
                "checked_at": saved_row["checked_at"],
            }
        except APIError as exc:
            raise _handle_supabase_error(exc) from exc

    return router
