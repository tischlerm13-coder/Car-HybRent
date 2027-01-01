import base64
import json
import os
import re
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

# הוספת תיקיית server ל-sys.path לצורך הרצה מכל תיקיית עבודה
SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from routes.driver_license_uploads import (  # noqa: E402
    MAX_FILE_SIZE_BYTES,
    SIGNED_URL_EXPIRES_IN_SECONDS,
    STORAGE_BUCKET,
    TABLE_NAME,
    _validate_service_role_key,
    create_driver_license_uploads_router,
    sanitize_original_filename,
)


def _make_fake_jwt(role: str) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode("ascii")
    payload = (
        base64.urlsafe_b64encode(json.dumps({"role": role}).encode("utf-8"))
        .rstrip(b"=")
        .decode("ascii")
    )
    return f"{header}.{payload}.signature"


class FakeStorageBucket:
    def __init__(self, fail_upload=False, fail_remove_paths=None, fail_signed_url=False):
        self.files = {}
        self.uploaded_calls = []
        self.removed_calls = []
        self.signed_url_calls = []
        self.fail_upload = fail_upload
        self.fail_remove_paths = set(fail_remove_paths or [])
        self.fail_signed_url = fail_signed_url

    def upload(self, path, file, file_options=None):
        self.uploaded_calls.append({"path": path, "size": len(file), "file_options": file_options})
        if self.fail_upload:
            raise RuntimeError("storage upload error")
        self.files[path] = file
        return {"Key": path}

    def remove(self, paths):
        self.removed_calls.append(list(paths))
        for path in paths:
            if path in self.fail_remove_paths:
                raise RuntimeError(f"failed to remove {path}")
            self.files.pop(path, None)
        return [{"name": p} for p in paths]

    def create_signed_url(self, path, expires_in):
        self.signed_url_calls.append({"path": path, "expires_in": expires_in})
        if self.fail_signed_url:
            raise RuntimeError("failed to sign url")
        return {
            "signedURL": f"https://example.supabase.co/storage/v1/object/sign/{STORAGE_BUCKET}/{path}?token=abc123"
        }


class FakeStorage:
    def __init__(self, bucket: FakeStorageBucket):
        self._bucket = bucket

    def from_(self, bucket_name: str) -> FakeStorageBucket:
        assert bucket_name == STORAGE_BUCKET
        return self._bucket


class FakeTableQuery:
    def __init__(self, store: dict, fail_upsert: bool = False):
        self._store = store
        self._fail_upsert = fail_upsert
        self._op = None
        self._filters = {}
        self._payload = None
        self._on_conflict = None

    def select(self, _columns: str):
        self._op = "select"
        return self

    def eq(self, column: str, value):
        self._filters[column] = value
        return self

    def upsert(self, payload: dict, on_conflict: str = ""):
        self._op = "upsert"
        self._payload = dict(payload)
        self._on_conflict = on_conflict
        return self

    def execute(self):
        if self._op == "select":
            user_id = self._filters.get("user_id")
            row = self._store.get(user_id)
            return SimpleNamespace(data=[dict(row)] if row else [])

        if self._op == "upsert":
            if self._fail_upsert:
                raise RuntimeError("simulated db failure")
            assert self._on_conflict == "user_id"
            user_id = self._payload["user_id"]
            existing = self._store.get(user_id)
            row = {
                "id": existing["id"] if existing else f"00000000-0000-0000-0000-00000000000{user_id}",
                "user_id": user_id,
                "storage_path": self._payload["storage_path"],
                "original_filename": self._payload["original_filename"],
                "content_type": self._payload["content_type"],
                "file_size_bytes": self._payload["file_size_bytes"],
                "status": self._payload["status"],
                "uploaded_at": self._payload["uploaded_at"],
                "updated_at": self._payload["uploaded_at"],
            }
            self._store[user_id] = row
            return SimpleNamespace(data=[dict(row)])

        raise AssertionError(f"Unsupported operation: {self._op}")


class FakeSupabaseClient:
    def __init__(self, bucket: FakeStorageBucket, fail_upsert: bool = False):
        self.rows_by_user_id = {}
        self.storage = FakeStorage(bucket)
        self.fail_upsert = fail_upsert

    def table(self, name: str) -> FakeTableQuery:
        assert name == TABLE_NAME
        return FakeTableQuery(self.rows_by_user_id, fail_upsert=self.fail_upsert)


class DriverLicenseUploadsTests(unittest.TestCase):
    def _build_client(self, current_user=None, fail_upload=False, fail_upsert=False, fail_remove_paths=None):
        bucket = FakeStorageBucket(fail_upload=fail_upload, fail_remove_paths=fail_remove_paths)
        fake_supabase = FakeSupabaseClient(bucket=bucket, fail_upsert=fail_upsert)

        def fake_get_current_user():
            if current_user is None:
                raise HTTPException(status_code=401, detail="נדרשת התחברות לביצוע פעולה זו")
            return current_user

        app = FastAPI()
        app.include_router(
            create_driver_license_uploads_router(
                fake_get_current_user,
                supabase_client=fake_supabase,
                supabase_url_override="https://example.supabase.co",
            )
        )
        return TestClient(app), fake_supabase, bucket

    def test_service_role_key_validation_blocks_anon_and_publishable(self):
        with self.assertRaises(HTTPException) as ctx_anon:
            _validate_service_role_key(_make_fake_jwt("anon"))
        self.assertEqual(ctx_anon.exception.status_code, 503)

        with self.assertRaises(HTTPException) as ctx_pub:
            _validate_service_role_key("sb_publishable_123456")
        self.assertEqual(ctx_pub.exception.status_code, 503)

        with self.assertRaises(HTTPException) as ctx_empty:
            _validate_service_role_key("")
        self.assertEqual(ctx_empty.exception.status_code, 503)

        # מפתחות service_role / secret תקינים עוברים ללא שגיאה
        _validate_service_role_key(_make_fake_jwt("service_role"))
        _validate_service_role_key("sb_secret_abcdef123456")

    def test_requires_authentication(self):
        client, _, _ = self._build_client(current_user=None)
        self.assertEqual(client.get("/api/driver-license-uploads").status_code, 401)
        self.assertEqual(client.get("/api/driver-license-uploads/signed-url").status_code, 401)
        resp = client.post(
            "/api/driver-license-uploads",
            files={"file": ("license.jpg", b"\xff\xd8\xff\xe0test", "image/jpeg")},
        )
        self.assertEqual(resp.status_code, 401)

    def test_get_metadata_when_no_upload_exists(self):
        client, _, _ = self._build_client(current_user={"id": 7, "email": "u@example.com"})
        resp = client.get("/api/driver-license-uploads")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"has_upload": False, "upload": None})

    def test_upload_jpeg_png_pdf_and_filename_sanitization(self):
        client, fake_db, bucket = self._build_client(current_user={"id": 42, "email": "u@example.com"})

        jpeg_bytes = b"\xff\xd8\xff\xe0" + b"0" * 100
        resp = client.post(
            "/api/driver-license-uploads",
            files={"file": ("../../etc\\my license.jpg", jpeg_bytes, "image/jpeg")},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertFalse(body["replaced"])
        self.assertEqual(body["upload"]["original_filename"], "my license.jpg")
        self.assertEqual(body["upload"]["content_type"], "image/jpeg")
        self.assertEqual(body["upload"]["file_size_bytes"], len(jpeg_bytes))
        self.assertEqual(body["upload"]["status"], "pending_review")
        self.assertNotIn("storage_path", body["upload"])

        saved_path = fake_db.rows_by_user_id[42]["storage_path"]
        self.assertRegex(saved_path, r"^42/[0-9a-f]{32}\.jpg$")
        self.assertIn(saved_path, bucket.files)

        # החלפה ל-PDF — מוחק את ה-JPEG הישן ומעדכן ל-pending_review
        pdf_bytes = b"%PDF-1.7\n%sample"
        resp2 = client.post(
            "/api/driver-license-uploads",
            files={"file": ("רישיון נהיגה.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(resp2.status_code, 200)
        body2 = resp2.json()
        self.assertTrue(body2["replaced"])
        self.assertEqual(body2["upload"]["content_type"], "application/pdf")
        self.assertEqual(body2["upload"]["status"], "pending_review")
        new_path = fake_db.rows_by_user_id[42]["storage_path"]
        self.assertRegex(new_path, r"^42/[0-9a-f]{32}\.pdf$")
        self.assertNotIn(saved_path, bucket.files)
        self.assertIn(new_path, bucket.files)

        # החלפה ל-PNG
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"1" * 50
        resp3 = client.post(
            "/api/driver-license-uploads",
            files={"file": ("license.png", png_bytes, "image/png")},
        )
        self.assertEqual(resp3.status_code, 200)
        self.assertEqual(resp3.json()["upload"]["content_type"], "image/png")

    def test_rejects_empty_oversized_invalid_magic_and_mismatched_content_type(self):
        client, _, bucket = self._build_client(current_user={"id": 9, "email": "u@example.com"})

        # קובץ ריק
        r_empty = client.post(
            "/api/driver-license-uploads",
            files={"file": ("empty.jpg", b"", "image/jpeg")},
        )
        self.assertEqual(r_empty.status_code, 400)

        # קובץ חורג מ-5MB בבייט אחד
        oversized = b"\xff\xd8\xff" + b"a" * (MAX_FILE_SIZE_BYTES - 2)
        self.assertEqual(len(oversized), MAX_FILE_SIZE_BYTES + 1)
        r_big = client.post(
            "/api/driver-license-uploads",
            files={"file": ("huge.jpg", oversized, "image/jpeg")},
        )
        self.assertEqual(r_big.status_code, 413)

        # WebP מזויף עם סיומת jpg ו-header של jpeg
        webp_bytes = b"RIFF\x24\x00\x00\x00WEBPVP8 "
        r_webp = client.post(
            "/api/driver-license-uploads",
            files={"file": ("fake.jpg", webp_bytes, "image/jpeg")},
        )
        self.assertEqual(r_webp.status_code, 400)

        # אי-התאמה בין Content-Type מוצהר לתוכן האמיתי
        r_mismatch = client.post(
            "/api/driver-license-uploads",
            files={"file": ("doc.pdf", b"\xff\xd8\xff\xe0data", "application/pdf")},
        )
        self.assertEqual(r_mismatch.status_code, 400)

        self.assertEqual(bucket.uploaded_calls, [])

    def test_db_failure_rolls_back_uploaded_storage_file(self):
        client, _, bucket = self._build_client(
            current_user={"id": 12, "email": "u@example.com"},
            fail_upsert=True,
        )
        resp = client.post(
            "/api/driver-license-uploads",
            files={"file": ("license.pdf", b"%PDF-1.4\ncontent", "application/pdf")},
        )
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(len(bucket.uploaded_calls), 1)
        uploaded_path = bucket.uploaded_calls[0]["path"]
        self.assertEqual(bucket.removed_calls, [[uploaded_path]])
        self.assertEqual(bucket.files, {})

    def test_signed_url_returns_404_when_missing_and_url_when_present(self):
        client, _, bucket = self._build_client(current_user={"id": 5, "email": "u@example.com"})
        r_missing = client.get("/api/driver-license-uploads/signed-url")
        self.assertEqual(r_missing.status_code, 404)

        client.post(
            "/api/driver-license-uploads",
            files={"file": ("dl.png", b"\x89PNG\r\n\x1a\n1234", "image/png")},
        )
        r_signed = client.get("/api/driver-license-uploads/signed-url")
        self.assertEqual(r_signed.status_code, 200)
        data = r_signed.json()
        self.assertEqual(data["expires_in"], SIGNED_URL_EXPIRES_IN_SECONDS)
        self.assertTrue(data["signed_url"].startswith("https://example.supabase.co/storage/v1/object/sign/"))
        self.assertEqual(bucket.signed_url_calls[0]["expires_in"], SIGNED_URL_EXPIRES_IN_SECONDS)

    def test_sanitize_long_filename_truncates_to_255_preserving_extension(self):
        long_name = "a" * 300 + ".pdf"
        sanitized = sanitize_original_filename(long_name, "pdf")
        self.assertEqual(len(sanitized), 255)
        self.assertTrue(sanitized.endswith(".pdf"))
        self.assertEqual(
            sanitize_original_filename("../../etc\\my license\x00\n.jpg", "jpg"),
            "my license.jpg",
        )
        self.assertEqual(sanitize_original_filename("...", "png"), "driver_license.png")

    def test_replace_succeeds_when_old_file_delete_fails_best_effort(self):
        client, fake_db, bucket = self._build_client(current_user={"id": 21, "email": "u@example.com"})
        r1 = client.post(
            "/api/driver-license-uploads",
            files={"file": ("first.jpg", b"\xff\xd8\xff\xe0first", "image/jpeg")},
        )
        self.assertEqual(r1.status_code, 200)
        old_path = fake_db.rows_by_user_id[21]["storage_path"]
        bucket.fail_remove_paths.add(old_path)

        r2 = client.post(
            "/api/driver-license-uploads",
            files={"file": ("second.png", b"\x89PNG\r\n\x1a\nsecond", "image/png")},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["replaced"])
        self.assertEqual(r2.json()["upload"]["original_filename"], "second.png")

    def test_exact_5mb_boundary_is_accepted(self):
        client, _, _ = self._build_client(current_user={"id": 30, "email": "u@example.com"})
        exact_5mb = b"\xff\xd8\xff" + b"x" * (MAX_FILE_SIZE_BYTES - 3)
        self.assertEqual(len(exact_5mb), MAX_FILE_SIZE_BYTES)
        resp = client.post(
            "/api/driver-license-uploads",
            files={"file": ("exact.jpg", exact_5mb, "image/jpeg")},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["upload"]["file_size_bytes"], MAX_FILE_SIZE_BYTES)
        self.assertIn("extraction", resp.json())

    def test_upload_includes_extraction_result_when_ocr_finds_date(self):
        client, fake_db, _ = self._build_client(current_user={"id": 31, "email": "u@example.com"})
        expected_extraction = {"status": "FOUND", "expiry_date": "2028-08-15"}
        jpeg_bytes = b"\xff\xd8\xff\xe0synthetic"

        with patch(
            "routes.driver_license_uploads.extract_license_expiry_date",
            return_value=expected_extraction,
        ) as mock_extract:
            resp = client.post(
                "/api/driver-license-uploads",
                files={"file": ("license.jpg", jpeg_bytes, "image/jpeg")},
            )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["extraction"], expected_extraction)
        self.assertEqual(body["upload"]["status"], "pending_review")
        self.assertEqual(fake_db.rows_by_user_id[31]["status"], "pending_review")
        mock_extract.assert_called_once_with(jpeg_bytes, "image/jpeg")

    def test_ocr_failure_does_not_fail_upload_and_preserves_pending_review(self):
        client, fake_db, bucket = self._build_client(current_user={"id": 32, "email": "u@example.com"})
        pdf_bytes = b"%PDF-1.7\nsynthetic"

        with patch(
            "routes.driver_license_uploads.extract_license_expiry_date",
            side_effect=RuntimeError("simulated OCR crash"),
        ):
            resp = client.post(
                "/api/driver-license-uploads",
                files={"file": ("license.pdf", pdf_bytes, "application/pdf")},
            )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["upload"]["status"], "pending_review")
        self.assertEqual(body["extraction"], {"status": "UNREADABLE", "expiry_date": None})
        saved_path = fake_db.rows_by_user_id[32]["storage_path"]
        self.assertIn(saved_path, bucket.files)


if __name__ == "__main__":
    unittest.main()
