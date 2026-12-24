import os
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from supabase import create_client, Client
from dotenv import load_dotenv
import bcrypt

from auth import build_current_user_dependency, create_access_token
from rate_limiter import SlidingWindowRateLimiter, rate_limit_dependency
from routes.driver_license_uploads import create_driver_license_uploads_router
from routes.driver_licenses import create_driver_licenses_router
from routes.notifications import create_notifications_router
from routes.payment_methods import create_payment_methods_router
from routes.vehicle_categories import create_vehicle_categories_router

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
class UserCredentials(BaseModel):
    email: str
    password: str


# --- נקודת קצה: הרשמה ---
@app.post("/api/register", dependencies=[Depends(enforce_register_rate_limit)])
def register(credentials: UserCredentials):
    email = credentials.email
    password = credentials.password

    # בדיקה אם המשתמש כבר קיים
    existing = supabase.table("users").select("id").eq("email", email).execute()
    if existing.data:
        raise HTTPException(status_code=400, detail="המייל כבר רשום במערכת")

    # הצפנת הסיסמה לפני השמירה
    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    # שמירה בבסיס הנתונים
    supabase.table("users").insert({
        "email": email,
        "password_hash": password_hash
    }).execute()

    return {"message": "ההרשמה הושלמה בהצלחה!"}


# --- נקודת קצה: כניסה ---
@app.post("/api/login", dependencies=[Depends(enforce_login_rate_limit)])
def login(credentials: UserCredentials):
    email = credentials.email
    password = credentials.password

    # חיפוש המשתמש בבסיס הנתונים
    result = supabase.table("users").select("*").eq("email", email).execute()

    if not result.data:
        raise HTTPException(status_code=401, detail="מייל או סיסמה שגויים")

    user = result.data[0]

    # אימות הסיסמה מול הגרסה המוצפנת
    password_matches = bcrypt.checkpw(
        password.encode("utf-8"),
        user["password_hash"].encode("utf-8")
    )

    if not password_matches:
        raise HTTPException(status_code=401, detail="מייל או סיסמה שגויים")

    access_token = create_access_token(user["id"], user["email"])
    return {
        "message": f"ברוך הבא, {email}!",
        "user_id": user["id"],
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


# נקודת קצה לבדיקה שהשרת עובד
@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/hello/{name}")
def hello(name: str):
    return {"message": "hello", "name": name}
    
