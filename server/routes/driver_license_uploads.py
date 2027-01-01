import base64
from datetime import datetime, timezone
import json
import logging
import os
import re
from typing import Callable, Optional, Tuple
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from postgrest.exceptions import APIError
from starlette.concurrency import run_in_threadpool
from supabase import Client, create_client

from services.driver_license_ocr_service import (
    ExpirationExtractionStatus,
    build_extraction_result,
    extract_license_expiry_date,
)

try:
    from storage3.utils import StorageException
except Exception:  # pragma: no cover - fallback if storage3 layout changes
    StorageException = Exception  # type: ignore[misc, assignment]

logger = logging.getLogger(__name__)

TABLE_NAME = "driver_license_uploads"
STORAGE_BUCKET = "driver-licenses"
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB = 5,242,880 bytes
READ_CHUNK_SIZE = 64 * 1024  # 64 KB chunks to enforce size cap while streaming
MAX_FILENAME_LENGTH = 255
SIGNED_URL_EXPIRES_IN_SECONDS = 90  # קישור צפייה זמני קצר-תוקף (60-120 שניות)

SAFE_SELECT_COLUMNS = (
    "id, original_filename, content_type, file_size_bytes, status, uploaded_at, updated_at"
)

ALLOWED_MAGIC_SIGNATURES: Tuple[Tuple[bytes, str, str], ...] = (
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a", "image/png", "png"),
    (b"%PDF-", "application/pdf", "pdf"),
)

CONTENT_TYPE_ALIASES = {
    "image/jpg": "image/jpeg",
    "image/pjpeg": "image/jpeg",
}

CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _extract_jwt_role(api_key: str) -> Optional[str]:
    """מחלץ את שדה role מתוך JWT של Supabase לצורך וידוא שלא נעשה שימוש במפתח anon."""
    parts = api_key.split(".")
    if len(parts) != 3:
        return None
    payload_b64 = parts[1]
    padding = "=" * (-len(payload_b64) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload_b64 + padding)
        payload = json.loads(decoded.decode("utf-8"))
    except Exception:
        return None
    role = payload.get("role")
    return role if isinstance(role, str) else None


def _validate_service_role_key(api_key: str) -> None:
    """מוודא שהמפתח הוא service_role / secret key של צד שרת ולא anon/publishable key."""
    cleaned = (api_key or "").strip()
    if not cleaned:
        raise HTTPException(
            status_code=503,
            detail="חסרה הגדרת מפתח service_role (SUPABASE_SERVICE_ROLE_KEY) בשרת",
        )

    if cleaned.startswith("sb_publishable_"):
        raise HTTPException(
            status_code=503,
            detail="אסור להשתמש במפתח publishable/anon עבור העלאת רישיון נהיגה. יש להגדיר SUPABASE_SERVICE_ROLE_KEY.",
        )

    if cleaned.startswith("sb_secret_"):
        return

    jwt_role = _extract_jwt_role(cleaned)
    if jwt_role == "service_role":
        return

    raise HTTPException(
        status_code=503,
        detail="נדרש מפתח service_role של Supabase (SUPABASE_SERVICE_ROLE_KEY) עבור טבלת ואחסון רישיונות הנהיגה.",
    )


def _create_dedicated_service_role_client() -> Tuple[Client, str]:
    """יוצר קליינט Supabase ייעודי עם service_role בלבד מבלי לדרוס קליינט קיים בשרת."""
    supabase_url = (os.getenv("SUPABASE_URL") or "").strip()
    if not supabase_url:
        raise HTTPException(
            status_code=503,
            detail="חסרה הגדרת SUPABASE_URL בשרת",
        )

    # עדיפות למפתח ייעודי SUPABASE_SERVICE_ROLE_KEY; נפילה מבוקרת ל-SUPABASE_KEY רק אם הוא service_role מאומת
    service_role_key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY") or ""
    ).strip()
    _validate_service_role_key(service_role_key)

    return create_client(supabase_url, service_role_key), supabase_url


def detect_file_type_from_magic(data: bytes) -> Optional[Tuple[str, str]]:
    """מזהה סוג קובץ מאומת לפי magic bytes (ולא לפי header או סיומת שם קובץ)."""
    for signature, content_type, extension in ALLOWED_MAGIC_SIGNATURES:
        if data.startswith(signature):
            return content_type, extension
    return None


def validate_declared_content_type(declared: Optional[str], detected: str) -> None:
    """מאמת שאם נשלח Content-Type מפורש מהלקוח, הוא אינו סותר את סוג הקובץ האמיתי."""
    if not declared:
        return
    normalized = declared.split(";", 1)[0].strip().lower()
    if not normalized or normalized == "application/octet-stream":
        return
    normalized = CONTENT_TYPE_ALIASES.get(normalized, normalized)
    if normalized != detected:
        raise HTTPException(
            status_code=400,
            detail="סוג הקובץ המוצהר אינו תואם לתוכן הקובץ. יש להעלות קובץ JPEG, PNG או PDF תקין.",
        )


def sanitize_original_filename(raw_filename: Optional[str], fallback_extension: str) -> str:
    """מנקה שם קובץ מקורי לצורכי מטא-דאטה בלבד (ללא תווי נתיב או תווי בקרה, עד 255 תווים)."""
    fallback = f"driver_license.{fallback_extension}"
    if not raw_filename:
        return fallback

    cleaned = CONTROL_CHARS_RE.sub("", raw_filename)
    # הסרת כל רכיב נתיב בסגנון POSIX או Windows
    basename = re.split(r"[/\\]+", cleaned)[-1].strip()
    basename = basename.replace("..", "").strip(". ")

    if not basename:
        return fallback

    if len(basename) <= MAX_FILENAME_LENGTH:
        return basename

    stem, dot, ext = basename.rpartition(".")
    if dot and ext and len(ext) <= 16:
        max_stem_len = MAX_FILENAME_LENGTH - len(ext) - 1
        truncated = f"{stem[:max_stem_len]}.{ext}" if max_stem_len > 0 else basename[:MAX_FILENAME_LENGTH]
        return truncated

    return basename[:MAX_FILENAME_LENGTH]


async def read_upload_with_size_limit(upload: UploadFile) -> bytes:
    """קורא קובץ במקטעים עם מגבלה קשיחה של 5MB ודוחה קובץ ריק או חורג."""
    chunks = []
    total_bytes = 0
    try:
        while True:
            chunk = await upload.read(READ_CHUNK_SIZE)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > MAX_FILE_SIZE_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail="גודל הקובץ חורג מהמגבלה המותרת (עד 5 MB)",
                )
            chunks.append(chunk)
    finally:
        await upload.close()

    if total_bytes == 0:
        raise HTTPException(status_code=400, detail="לא ניתן להעלות קובץ ריק")

    return b"".join(chunks)


def _handle_db_error(exc: APIError) -> HTTPException:
    message = str(exc)
    if TABLE_NAME in message and (
        "does not exist" in message
        or "Could not find the table" in message
        or "PGRST205" in message
        or "42P01" in message
    ):
        return HTTPException(
            status_code=503,
            detail="טבלת driver_license_uploads עדיין לא נוצרה ב-Supabase. יש להריץ את server/sql/create_driver_license_uploads.sql.",
        )
    if "42501" in message or f"permission denied for table {TABLE_NAME}" in message:
        return HTTPException(
            status_code=503,
            detail="חסרות הרשאות PostgreSQL עבור service_role על טבלת driver_license_uploads.",
        )
    logger.error("Supabase DB error on %s: %s", TABLE_NAME, exc)
    return HTTPException(status_code=500, detail="אירעה שגיאה בעבודה מול מסד הנתונים")


def _extract_signed_url(response_data: object, supabase_url: str) -> Optional[str]:
    if not isinstance(response_data, dict):
        return None
    raw_url = (
        response_data.get("signedURL")
        or response_data.get("signedUrl")
        or response_data.get("signed_url")
    )
    if not isinstance(raw_url, str) or not raw_url.strip():
        return None

    url = raw_url.strip()
    if url.startswith(("http://", "https://")):
        return url

    base = supabase_url.rstrip("/")
    if not base:
        return url
    if url.startswith("/storage/v1/"):
        return f"{base}{url}"
    if url.startswith("/"):
        return f"{base}/storage/v1{url}"
    return f"{base}/storage/v1/{url}"


def _format_safe_row(row: dict) -> dict:
    return {
        "id": row["id"],
        "original_filename": row["original_filename"],
        "content_type": row["content_type"],
        "file_size_bytes": row["file_size_bytes"],
        "status": row["status"],
        "uploaded_at": row["uploaded_at"],
        "updated_at": row["updated_at"],
    }


def create_driver_license_uploads_router(
    get_current_user: Callable,
    supabase_client: Optional[Client] = None,
    supabase_url_override: Optional[str] = None,
) -> APIRouter:
    """יוצר ראוטר עצמאי ומאובטח להעלאה, צפייה ובדיקת סטטוס של רישיון נהיגה."""
    router = APIRouter(
        prefix="/api/driver-license-uploads",
        tags=["driver-license-uploads"],
    )

    cached_client: Optional[Client] = supabase_client
    cached_url: str = (supabase_url_override or os.getenv("SUPABASE_URL") or "").strip()

    def _get_service_client() -> Tuple[Client, str]:
        nonlocal cached_client, cached_url
        if cached_client is None:
            cached_client, cached_url = _create_dedicated_service_role_client()
        return cached_client, cached_url

    @router.post("")
    async def upload_or_replace_driver_license(
        file: UploadFile = File(...),
        current_user: dict = Depends(get_current_user),
    ):
        # 1. קריאת הקובץ במגבלת גודל קשיחה (עד 5MB, לא ריק)
        file_bytes = await read_upload_with_size_limit(file)

        # 2. אימות סוג קובץ לפי magic bytes (ולא רק לפי Content-Type או סיומת)
        detected = detect_file_type_from_magic(file_bytes)
        if detected is None:
            raise HTTPException(
                status_code=400,
                detail="סוג קובץ לא נתמך. ניתן להעלות קבצי JPEG, PNG או PDF בלבד.",
            )
        detected_content_type, safe_extension = detected
        validate_declared_content_type(file.content_type, detected_content_type)

        # 3. ניקוי שם קובץ מקורי למטא-דאטה בלבד ויצירת נתיב אחסון בטוח עם UUID
        user_id = int(current_user["id"])
        safe_filename = sanitize_original_filename(file.filename, safe_extension)
        new_storage_path = f"{user_id}/{uuid4().hex}.{safe_extension}"

        client, _ = _get_service_client()

        # 4. בדיקה האם קיימת העלאה קודמת כדי שנוכל למחוק את הקובץ הישן לאחר החלפה מוצלחת
        old_storage_path: Optional[str] = None
        try:
            existing_res = (
                client.table(TABLE_NAME)
                .select("storage_path")
                .eq("user_id", user_id)
                .execute()
            )
            if existing_res.data:
                old_storage_path = existing_res.data[0].get("storage_path")
        except APIError as exc:
            raise _handle_db_error(exc) from exc

        # 5. העלאת הקובץ החדש ל-Bucket הפרטי driver-licenses
        try:
            client.storage.from_(STORAGE_BUCKET).upload(
                path=new_storage_path,
                file=file_bytes,
                file_options={
                    "content-type": detected_content_type,
                    "x-upsert": "false",
                },
            )
        except StorageException as exc:
            logger.error(
                "Failed to upload driver license to storage for user %s: %s",
                user_id,
                exc,
            )
            raise HTTPException(
                status_code=502,
                detail="אירעה שגיאה בשמירת הקובץ באחסון. נא לנסות שוב.",
            ) from exc
        except Exception as exc:
            logger.error(
                "Unexpected error uploading driver license to storage for user %s: %s",
                user_id,
                exc,
            )
            raise HTTPException(
                status_code=502,
                detail="אירעה שגיאה בשמירת הקובץ באחסון. נא לנסות שוב.",
            ) from exc

        # 6. upsert לטבלה public.driver_license_uploads לפי user_id (איפוס סטטוס ועדכון uploaded_at)
        now_iso = datetime.now(timezone.utc).isoformat()
        upsert_payload = {
            "user_id": user_id,
            "storage_path": new_storage_path,
            "original_filename": safe_filename,
            "content_type": detected_content_type,
            "file_size_bytes": len(file_bytes),
            "status": "pending_review",
            "uploaded_at": now_iso,
        }

        try:
            upserted = (
                client.table(TABLE_NAME)
                .upsert(upsert_payload, on_conflict="user_id")
                .execute()
            )
            if not upserted.data:
                raise RuntimeError("DB upsert returned empty data")
            saved_row = upserted.data[0]
        except Exception as exc:
            # Rollback: מחיקת הקובץ החדש מה-Storage כדי לא להשאיר קבצים יתומים
            try:
                client.storage.from_(STORAGE_BUCKET).remove([new_storage_path])
            except Exception as cleanup_exc:
                logger.warning(
                    "Rollback cleanup failed for orphaned storage object %s (user %s): %s",
                    new_storage_path,
                    user_id,
                    cleanup_exc,
                )

            if isinstance(exc, APIError):
                raise _handle_db_error(exc) from exc
            logger.error("Unexpected DB error saving driver license for user %s: %s", user_id, exc)
            raise HTTPException(
                status_code=500,
                detail="אירעה שגיאה בשמירת פרטי רישיון הנהיגה במסד הנתונים",
            ) from exc

        # 7. מחיקת הקובץ הישן מה-Storage לאחר החלפה מוצלחת (best-effort)
        replaced = bool(old_storage_path)
        if old_storage_path and old_storage_path != new_storage_path:
            try:
                client.storage.from_(STORAGE_BUCKET).remove([old_storage_path])
            except Exception as cleanup_exc:
                logger.warning(
                    "Best-effort deletion of old driver license file %s failed (user %s): %s",
                    old_storage_path,
                    user_id,
                    cleanup_exc,
                )

        # 8. חילוץ תאריך תפוגה בלבד ב-OCR על הבייטים שכבר בזיכרון (כשל OCR אינו מכשיל את ההעלאה)
        try:
            extraction = await run_in_threadpool(
                extract_license_expiry_date,
                file_bytes,
                detected_content_type,
            )
        except Exception as exc:
            logger.warning(
                "Driver license OCR extraction failed unexpectedly (%s)",
                type(exc).__name__,
            )
            extraction = build_extraction_result(ExpirationExtractionStatus.UNREADABLE)

        return {
            "message": "רישיון הנהיגה הוחלף בהצלחה" if replaced else "רישיון הנהיגה הועלה בהצלחה",
            "replaced": replaced,
            "upload": _format_safe_row(saved_row),
            "extraction": extraction,
        }

    @router.get("")
    def get_my_driver_license_upload(current_user: dict = Depends(get_current_user)):
        user_id = int(current_user["id"])
        client, _ = _get_service_client()

        try:
            result = (
                client.table(TABLE_NAME)
                .select(SAFE_SELECT_COLUMNS)
                .eq("user_id", user_id)
                .execute()
            )
        except APIError as exc:
            raise _handle_db_error(exc) from exc

        if not result.data:
            return {
                "has_upload": False,
                "upload": None,
            }

        return {
            "has_upload": True,
            "upload": _format_safe_row(result.data[0]),
        }

    @router.get("/signed-url")
    def get_driver_license_signed_url(current_user: dict = Depends(get_current_user)):
        user_id = int(current_user["id"])
        client, supabase_url = _get_service_client()

        try:
            result = (
                client.table(TABLE_NAME)
                .select("storage_path, original_filename, content_type, status")
                .eq("user_id", user_id)
                .execute()
            )
        except APIError as exc:
            raise _handle_db_error(exc) from exc

        if not result.data:
            raise HTTPException(
                status_code=404,
                detail="לא נמצא רישיון נהיגה שהועלה עבור המשתמש",
            )

        record = result.data[0]
        storage_path = record.get("storage_path")
        if not storage_path:
            raise HTTPException(
                status_code=404,
                detail="לא נמצא קובץ רישיון נהיגה באחסון",
            )

        try:
            signed_res = client.storage.from_(STORAGE_BUCKET).create_signed_url(
                storage_path,
                SIGNED_URL_EXPIRES_IN_SECONDS,
            )
        except StorageException as exc:
            logger.error(
                "Failed to create signed URL for user %s: %s",
                user_id,
                exc,
            )
            raise HTTPException(
                status_code=502,
                detail="לא ניתן היה ליצור קישור צפייה זמני לקובץ",
            ) from exc
        except Exception as exc:
            logger.error(
                "Unexpected error creating signed URL for user %s: %s",
                user_id,
                exc,
            )
            raise HTTPException(
                status_code=502,
                detail="לא ניתן היה ליצור קישור צפייה זמני לקובץ",
            ) from exc

        signed_url = _extract_signed_url(signed_res, supabase_url)
        if not signed_url:
            raise HTTPException(
                status_code=502,
                detail="לא התקבל קישור צפייה תקין משרת האחסון",
            )

        return {
            "signed_url": signed_url,
            "expires_in": SIGNED_URL_EXPIRES_IN_SECONDS,
            "original_filename": record["original_filename"],
            "content_type": record["content_type"],
            "status": record["status"],
        }

    return router
