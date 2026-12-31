import os
import re
from typing import Dict, Tuple

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict
from supabase import create_client, Client
from dotenv import load_dotenv
import bcrypt

from auth import build_current_user_dependency, create_access_token
from rate_limiter import SlidingWindowRateLimiter, rate_limit_dependency
from routes.driver_license_uploads import create_driver_license_uploads_router
from routes.driver_licenses import create_driver_licenses_router
from routes.activity_zones import create_activity_zones_router
from routes.branches import create_branches_router
from routes.notifications import create_notifications_router
from routes.payment_methods import create_payment_methods_router
from routes.reservations import create_reservations_router
from routes.vehicle_categories import create_vehicle_categories_router
from routes.vehicles import create_vehicles_router

MIN_USERNAME_LENGTH = 3
MAX_USERNAME_LENGTH = 30
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_BYTES = 72
MAX_EMAIL_LENGTH = 255

USERNAME_REGEX = re.compile(r"^[\u05D0-\u05EAa-zA-Z0-9_-]+$")
EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

# טעינת משתני הסביבה מקובץ .env
load_dotenv()

# יצירת אפליקציית FastAPI
app = FastAPI()

# הרשאת הלקוח (React) לדבר עם השרת — CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# התחברות ל-Supabase
supabase_url = os.getenv("SUPABASE_URL")
supabase_key = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(supabase_url, supabase_key)
get_current_user = build_current_user_dependency(supabase)

# הגבלת קצב ניסיונות התחברות והרשמה למניעת ניסיונות אוטומטיים (Brute Force)
login_rate_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)
register_rate_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60)
enforce_login_rate_limit = rate_limit_dependency(login_rate_limiter, "login")
enforce_register_rate_limit = rate_limit_dependency(register_rate_limiter, "register")


# הגדרת מבנה הנתונים שמגיע מהלקוח
class UserLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identifier: str = ""
    email: str = ""
    password: str = ""


class UserRegister(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = ""
    email: str = ""
    password: str = ""
    confirm_password: str = ""


def _is_valid_email(email: str) -> bool:
    if not email or len(email) > MAX_EMAIL_LENGTH or not EMAIL_REGEX.fullmatch(email):
        return False
    local_part, domain = email.split("@", 1)
    if local_part.startswith(".") or local_part.endswith(".") or ".." in local_part:
        return False
    if domain.startswith(".") or domain.endswith(".") or ".." in domain:
        return False
    if any(label.startswith("-") or label.endswith("-") for label in domain.split(".")):
        return False
    return True


def _validate_registration(payload: UserRegister) -> Tuple[str, str, str, Dict[str, str]]:
    """מאמת את שדות ההרשמה בצד השרת ומחזיר ערכים מנורמלים ושגיאות ממופות לפי שדה."""
    username = payload.username.strip()
    email = payload.email.strip().lower()
    password = payload.password
    confirm_password = payload.confirm_password

    field_errors: Dict[str, str] = {}

    if not username:
        field_errors["username"] = "נא להזין שם משתמש"
    elif len(username) < MIN_USERNAME_LENGTH:
        field_errors["username"] = f"שם המשתמש חייב להכיל לפחות {MIN_USERNAME_LENGTH} תווים"
    elif len(username) > MAX_USERNAME_LENGTH:
        field_errors["username"] = f"שם המשתמש יכול להכיל עד {MAX_USERNAME_LENGTH} תווים"
    elif not USERNAME_REGEX.fullmatch(username):
        field_errors["username"] = (
            "שם המשתמש יכול להכיל אותיות בעברית או באנגלית, ספרות, קו תחתון (_) או מקף (-) בלבד"
        )

    if not email:
        field_errors["email"] = "נא להזין כתובת מייל"
    elif not _is_valid_email(email):
        field_errors["email"] = "פורמט כתובת המייל אינו תקין"

    if not password or not password.strip():
        field_errors["password"] = "נא להזין סיסמה"
    elif len(password) < MIN_PASSWORD_LENGTH:
        field_errors["password"] = f"הסיסמה חייבת להכיל לפחות {MIN_PASSWORD_LENGTH} תווים"
    elif len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        field_errors["password"] = "הסיסמה ארוכה מדי (עד 72 תווים)"

    if not confirm_password:
        field_errors["confirm_password"] = "נא לאמת את הסיסמה"
    elif confirm_password != password:
        field_errors["confirm_password"] = "הסיסמאות אינן תואמות"

    return username, email, password, field_errors


def _handle_users_supabase_error(exc: APIError) -> JSONResponse:
    """מתרגם שגיאות Supabase/PostgreSQL להודעות ברורות בעברית (כולל כפילויות ומיגרציה חסרה)."""
    message = str(exc).lower()

    if "23505" in message or "duplicate key" in message:
        if "username" in message:
            detail = "שם המשתמש כבר תפוס, נא לבחור שם אחר"
            return JSONResponse(
                status_code=409,
                content={"detail": detail, "field_errors": {"username": detail}},
            )
        if "email" in message:
            detail = "כתובת המייל כבר רשומה במערכת"
            return JSONResponse(
                status_code=409,
                content={"detail": detail, "field_errors": {"email": detail}},
            )
        return JSONResponse(
            status_code=409,
            content={"detail": "כתובת המייל או שם המשתמש כבר רשומים במערכת"},
        )

    if "username" in message and (
        "42703" in message
        or "pgrst204" in message
        or "does not exist" in message
        or "could not find" in message
    ):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "עמודת username עדיין לא נוצרה בטבלת users ב-Supabase. יש להריץ את הקובץ server/sql/add_username_to_users.sql."
            },
        )

    return JSONResponse(
        status_code=500,
        content={"detail": "אירעה שגיאה בעבודה מול מסד הנתונים"},
    )


# --- נקודת קצה: הרשמה ---
@app.post("/api/register", status_code=201, dependencies=[Depends(enforce_register_rate_limit)])
def register(credentials: UserRegister):
    username, email, password, field_errors = _validate_registration(credentials)
    if field_errors:
        return JSONResponse(
            status_code=422,
            content={
                "detail": next(iter(field_errors.values())),
                "field_errors": field_errors,
            },
        )

    try:
        # בדיקת כפילות מייל ושם משתמש (ללא תלות באותיות גדולות/קטנות ועם אימות התאמה מדויקת)
        existing_email_res = (
            supabase.table("users").select("id, email").ilike("email", email).execute()
        )
        email_taken = any(
            (row.get("email") or "").strip().lower() == email
            for row in (existing_email_res.data or [])
        )

        existing_username_res = (
            supabase.table("users").select("id, username").ilike("username", username).execute()
        )
        username_taken = any(
            (row.get("username") or "").strip().lower() == username.lower()
            for row in (existing_username_res.data or [])
        )

        conflict_errors: Dict[str, str] = {}
        if username_taken:
            conflict_errors["username"] = "שם המשתמש כבר תפוס, נא לבחור שם אחר"
        if email_taken:
            conflict_errors["email"] = "כתובת המייל כבר רשומה במערכת"

        if conflict_errors:
            summary = (
                "שם המשתמש וכתובת המייל כבר רשומים במערכת"
                if len(conflict_errors) > 1
                else next(iter(conflict_errors.values()))
            )
            return JSONResponse(
                status_code=409,
                content={"detail": summary, "field_errors": conflict_errors},
            )

        # הצפנת הסיסמה לפני השמירה
        password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

        # שמירה בבסיס הנתונים כולל שם המשתמש
        inserted = supabase.table("users").insert({
            "username": username,
            "email": email,
            "password_hash": password_hash,
        }).execute()
    except APIError as exc:
        return _handle_users_supabase_error(exc)

    created_row = (inserted.data or [{}])[0]
    return {
        "message": "ההרשמה הושלמה בהצלחה! כעת ניתן להתחבר.",
        "user": {
            "id": created_row.get("id"),
            "username": created_row.get("username", username),
            "email": created_row.get("email", email),
        },
    }


# --- נקודת קצה: כניסה ---
@app.post("/api/login", dependencies=[Depends(enforce_login_rate_limit)])
def login(credentials: UserLogin):
    raw_identifier = (credentials.identifier or credentials.email).strip()
    password = credentials.password

    if not raw_identifier or not password:
        raise HTTPException(status_code=400, detail="נא למלא שם משתמש או אימייל וסיסמה")

    normalized_identifier = raw_identifier.lower()
    lookup_column = "email" if "@" in raw_identifier else "username"

    try:
        # חיפוש המשתמש לפי אימייל (אם מכיל @) או לפי שם משתמש, ללא תלות באותיות גדולות/קטנות
        result = (
            supabase.table("users")
            .select("*")
            .ilike(lookup_column, normalized_identifier)
            .execute()
        )
    except APIError as exc:
        message = str(exc).lower()
        if lookup_column == "username" and (
            "42703" in message
            or "pgrst204" in message
            or "does not exist" in message
            or "could not find" in message
        ):
            raise HTTPException(
                status_code=503,
                detail="עמודת username עדיין לא נוצרה בטבלת users ב-Supabase. יש להריץ את הקובץ server/sql/add_username_to_users.sql.",
            ) from exc
        raise HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים") from exc

    matched_users = [
        row
        for row in (result.data or [])
        if (row.get(lookup_column) or "").strip().lower() == normalized_identifier
    ]
    if not matched_users:
        raise HTTPException(status_code=401, detail="שם משתמש/אימייל או סיסמה שגויים")

    user = matched_users[0]

    # אימות הסיסמה מול הגרסה המוצפנת (הגנה מפני חריגת 72 בייטים ב-bcrypt)
    password_bytes = password.encode("utf-8")
    if len(password_bytes) > MAX_PASSWORD_BYTES:
        raise HTTPException(status_code=401, detail="שם משתמש/אימייל או סיסמה שגויים")

    password_matches = bcrypt.checkpw(
        password_bytes,
        user["password_hash"].encode("utf-8")
    )

    if not password_matches:
        raise HTTPException(status_code=401, detail="שם משתמש/אימייל או סיסמה שגויים")

    access_token = create_access_token(user["id"], user["email"])
    display_name = user.get("username") or user["email"]
    return {
        "message": f"ברוך הבא, {display_name}!",
        "user_id": user["id"],
        "email": user["email"],
        "username": user.get("username"),
        "access_token": access_token,
        "token_type": "bearer",
    }


@app.get("/api/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return {"id": current_user["id"], "email": current_user["email"]}


app.include_router(create_payment_methods_router(supabase, get_current_user))
app.include_router(create_driver_licenses_router(supabase, get_current_user))
app.include_router(create_driver_license_uploads_router(get_current_user))
app.include_router(create_notifications_router(supabase, get_current_user))
app.include_router(create_vehicle_categories_router(supabase, get_current_user))
app.include_router(create_vehicles_router(supabase, get_current_user))
app.include_router(create_branches_router(supabase, get_current_user))
app.include_router(create_activity_zones_router(supabase, get_current_user))
app.include_router(create_reservations_router(supabase, get_current_user))


# נקודת קצה לבדיקה שהשרת עובד
@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/hello/{name}")
def hello(name: str):
    return {"message": "hello", "name": name}
    
