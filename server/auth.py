import base64
import hashlib
import hmac
import json
import os
import time
from typing import Optional

from fastapi import Header, HTTPException
from supabase import Client

TOKEN_TTL_SECONDS = 60 * 60 * 24  # 24 שעות


def _get_signing_key() -> bytes:
    """מחזיר מפתח חתימה ייעודי מהשרת (AUTH_SECRET) ללא תלות ב-SUPABASE_KEY."""
    auth_secret = (os.getenv("AUTH_SECRET") or "").strip()
    if not auth_secret:
        raise HTTPException(
            status_code=500,
            detail="תצורת האימות בשרת חסרה: יש להגדיר AUTH_SECRET במשתני הסביבה",
        )
    return auth_secret.encode("utf-8")


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(user_id: int, email: str) -> str:
    """יוצר טוקן חתום (HMAC-SHA256) עבור משתמש שהתחבר בהצלחה."""
    now = int(time.time())
    payload = {
        "sub": int(user_id),
        "email": email,
        "iat": now,
        "exp": now + TOKEN_TTL_SECONDS,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    signature = hmac.new(_get_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(signature)}"


def verify_access_token(token: str) -> dict:
    """מאמת חתימה ותוקף של טוקן ומחזיר את ה-payload שלו."""
    try:
        payload_b64, sig_b64 = token.split(".", 1)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="טוקן אימות לא תקין") from exc

    expected_sig = hmac.new(_get_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="טוקן אימות לא תקין") from exc

    if not hmac.compare_digest(expected_sig, provided_sig):
        raise HTTPException(status_code=401, detail="טוקן אימות לא תקין")

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="טוקן אימות פגום") from exc

    if int(payload.get("exp", 0)) <= int(time.time()):
        raise HTTPException(status_code=401, detail="פג תוקף ההתחברות, נא להתחבר מחדש")

    if not isinstance(payload.get("sub"), int):
        raise HTTPException(status_code=401, detail="טוקן אימות לא תקין")

    return payload


def build_current_user_dependency(supabase: Client):
    """בונה תלות FastAPI לאימות המשתמש מתוך כותרת Authorization בלבד."""

    def get_current_user(authorization: Optional[str] = Header(default=None)) -> dict:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="נדרשת התחברות לביצוע פעולה זו")

        token = authorization[len("Bearer "):].strip()
        if not token:
            raise HTTPException(status_code=401, detail="נדרשת התחברות לביצוע פעולה זו")

        payload = verify_access_token(token)
        user_id = payload["sub"]

        result = supabase.table("users").select("id, email").eq("id", user_id).execute()
        if not result.data:
            raise HTTPException(status_code=401, detail="משתמש לא נמצא או שאינו מורשה")

        return result.data[0]

    return get_current_user
