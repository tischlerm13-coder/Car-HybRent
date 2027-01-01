from datetime import date, datetime, timezone
import sys
from pathlib import Path
import unittest
import uuid

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from services.driver_license_service import (  # noqa: E402
    InvalidLicenseDateError,
    LicenseScenario,
    LicenseStatus,
    evaluate_license_expiration,
    resolve_scenario_expiry_date,
)

try:
    from fastapi import FastAPI  # noqa: E402
    from pydantic import ValidationError  # noqa: E402
    from routes.driver_licenses import (  # noqa: E402
        DriverLicenseVerifyRequest,
        create_driver_licenses_router,
    )

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


class TestDriverLicenseExpirationLogic(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 12, 20)

    def test_expired_when_before_today(self):
        result = evaluate_license_expiration(date(2026, 12, 19), today=self.today)
        self.assertEqual(result["status"], LicenseStatus.EXPIRED.value)
        self.assertFalse(result["can_proceed"])
        self.assertEqual(result["expiry_date"], date(2026, 12, 19))

    def test_valid_when_equal_to_today(self):
        result = evaluate_license_expiration(date(2026, 12, 20), today=self.today)
        self.assertEqual(result["status"], LicenseStatus.VALID.value)
        self.assertTrue(result["can_proceed"])
        self.assertEqual(result["expiry_date"], date(2026, 12, 20))

    def test_valid_when_after_today(self):
        result = evaluate_license_expiration(date(2027, 1, 15), today=self.today)
        self.assertEqual(result["status"], LicenseStatus.VALID.value)
        self.assertTrue(result["can_proceed"])
        self.assertEqual(result["expiry_date"], date(2027, 1, 15))

    def test_accepts_valid_iso_date_string(self):
        result = evaluate_license_expiration("2026-12-20", today=self.today)
        self.assertEqual(result["status"], LicenseStatus.VALID.value)
        self.assertTrue(result["can_proceed"])

    def test_missing_or_empty_dates_raise_error(self):
        for bad_value in (None, "", "   "):
            with self.subTest(bad_value=bad_value):
                with self.assertRaises(InvalidLicenseDateError):
                    evaluate_license_expiration(bad_value, today=self.today)

    def test_invalid_dates_and_types_raise_error(self):
        for bad_value in ("2026-02-30", "not-a-date", "2026/12/20", 20261220, True, False):
            with self.subTest(bad_value=bad_value):
                with self.assertRaises(InvalidLicenseDateError):
                    evaluate_license_expiration(bad_value, today=self.today)

    def test_valid_sample_scenario_resolves_to_valid(self):
        expiry = resolve_scenario_expiry_date(LicenseScenario.VALID_SAMPLE, today=self.today)
        result = evaluate_license_expiration(expiry, today=self.today)
        self.assertGreater(expiry, self.today)
        self.assertEqual(result["status"], "VALID")
        self.assertTrue(result["can_proceed"])

    def test_expired_sample_scenario_resolves_to_expired(self):
        expiry = resolve_scenario_expiry_date(LicenseScenario.EXPIRED_SAMPLE, today=self.today)
        result = evaluate_license_expiration(expiry, today=self.today)
        self.assertLess(expiry, self.today)
        self.assertEqual(result["status"], "EXPIRED")
        self.assertFalse(result["can_proceed"])


@unittest.skipUnless(HAS_FASTAPI, "FastAPI/Pydantic are installed inside the Docker container")
class TestDriverLicenseRouteAndSchema(unittest.TestCase):
    def test_rejects_arbitrary_expiry_date_and_user_id(self):
        with self.assertRaises(ValidationError):
            DriverLicenseVerifyRequest(scenario="VALID_SAMPLE", expiry_date="2030-01-01")
        with self.assertRaises(ValidationError):
            DriverLicenseVerifyRequest(scenario="VALID_SAMPLE", user_id=999)
        with self.assertRaises(ValidationError):
            DriverLicenseVerifyRequest(scenario="UNKNOWN")

    def test_preserves_verification_history_per_user(self):
        class FakeRes:
            def __init__(self, data):
                self.data = data

        class FakeTable:
            def __init__(self, rows):
                self.rows = rows
                self._insert = None

            def insert(self, data):
                self._insert = dict(data)
                return self

            def execute(self):
                row = dict(self._insert)
                row.setdefault("id", str(uuid.uuid4()))
                row.setdefault("checked_at", datetime.now(timezone.utc).isoformat())
                self.rows.append(row)
                return FakeRes([dict(row)])

        class FakeSupabase:
            def __init__(self):
                self.rows = []

            def table(self, name):
                assert name == "driver_licenses"
                return FakeTable(self.rows)

        sb = FakeSupabase()
        router = create_driver_licenses_router(sb, lambda: None)
        verify_fn = router.routes[0].endpoint
        user = {"id": 42, "email": "driver@example.com"}

        res1 = verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=user)
        res2 = verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.EXPIRED_SAMPLE), current_user=user)

        self.assertEqual(res1["status"], "VALID")
        self.assertTrue(res1["can_proceed"])
        self.assertEqual(res2["status"], "EXPIRED")
        self.assertFalse(res2["can_proceed"])
        self.assertEqual(len(sb.rows), 2)
        self.assertNotEqual(res1["verification_id"], res2["verification_id"])
        self.assertTrue(all(r["user_id"] == 42 for r in sb.rows))


@unittest.skipUnless(HAS_FASTAPI, "FastAPI/Pydantic are installed inside the Docker container")
class TestUploadedLicenseVerification(unittest.TestCase):
    def _build_client(self, current_user=None, uploads_by_user=None):
        from fastapi import HTTPException
        from fastapi.testclient import TestClient

        class FakeRes:
            def __init__(self, data):
                self.data = data

        class FakeTable:
            def __init__(self, name, license_rows, uploads):
                self._name = name
                self._license_rows = license_rows
                self._uploads = uploads
                self._op = None
                self._filters = {}
                self._insert = None
                self._limit = None
                self._order_desc = False

            def select(self, _cols):
                self._op = "select"
                return self

            def eq(self, col, val):
                self._filters[col] = val
                return self

            def order(self, _col, desc=False):
                self._order_desc = desc
                return self

            def limit(self, n):
                self._limit = n
                return self

            def insert(self, data):
                self._op = "insert"
                self._insert = dict(data)
                return self

            def execute(self):
                if self._name == "driver_license_uploads":
                    assert self._op == "select"
                    uid = self._filters.get("user_id")
                    row = self._uploads.get(uid)
                    data = [dict(row)] if row else []
                    if self._limit is not None:
                        data = data[: self._limit]
                    return FakeRes(data)

                if self._name == "driver_licenses":
                    if self._op == "insert":
                        row = dict(self._insert)
                        row.setdefault("id", str(uuid.uuid4()))
                        row.setdefault("checked_at", datetime.now(timezone.utc).isoformat())
                        self._license_rows.append(row)
                        return FakeRes([dict(row)])
                    if self._op == "select":
                        uid = self._filters.get("user_id")
                        out = [dict(r) for r in self._license_rows if r.get("user_id") == uid]
                        if self._order_desc:
                            out.reverse()
                        if self._limit is not None:
                            out = out[: self._limit]
                        return FakeRes(out)

                if self._name == "notifications":
                    return FakeRes([])

                raise AssertionError(f"Unexpected table: {self._name}")

        class FakeSupabase:
            def __init__(self, uploads):
                self.license_rows = []
                self.uploads = {k: dict(v) for k, v in (uploads or {}).items()}

            def table(self, name):
                return FakeTable(name, self.license_rows, self.uploads)

        def fake_get_current_user():
            if current_user is None:
                raise HTTPException(status_code=401, detail="נדרשת התחברות לביצוע פעולה זו")
            return current_user

        sb = FakeSupabase(uploads_by_user)
        app = FastAPI()
        app.include_router(create_driver_licenses_router(sb, fake_get_current_user))
        return TestClient(app), sb

    def test_uploaded_confirmed_valid_date_keeps_upload_pending_review(self):
        client, sb = self._build_client(
            current_user={"id": 10, "email": "u@example.com"},
            uploads_by_user={10: {"user_id": 10, "status": "pending_review"}},
        )
        resp = client.post(
            "/api/driver-licenses/verify",
            json={"scenario": "UPLOADED_CONFIRMED", "expiry_date": "2030-08-15"},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["scenario"], "UPLOADED_CONFIRMED")
        self.assertEqual(body["expiry_date"], "2030-08-15")
        self.assertEqual(body["status"], "VALID")
        self.assertTrue(body["can_proceed"])
        self.assertEqual(body["document_status"], "pending_review")
        self.assertEqual(sb.uploads[10]["status"], "pending_review")
        self.assertEqual(len(sb.license_rows), 1)

    def test_manual_confirmed_valid_and_expired_dates(self):
        client, sb = self._build_client(
            current_user={"id": 11, "email": "u@example.com"},
            uploads_by_user={11: {"user_id": 11, "status": "pending_review"}},
        )
        resp_valid = client.post(
            "/api/driver-licenses/verify",
            json={"scenario": "MANUAL_CONFIRMED", "expiry_date": "2031-01-20"},
        )
        self.assertEqual(resp_valid.status_code, 200)
        self.assertEqual(resp_valid.json()["status"], "VALID")
        self.assertTrue(resp_valid.json()["can_proceed"])
        self.assertEqual(resp_valid.json()["scenario"], "MANUAL_CONFIRMED")

        resp_expired = client.post(
            "/api/driver-licenses/verify",
            json={"scenario": "MANUAL_CONFIRMED", "expiry_date": "2020-01-01"},
        )
        self.assertEqual(resp_expired.status_code, 200)
        self.assertEqual(resp_expired.json()["status"], "EXPIRED")
        self.assertFalse(resp_expired.json()["can_proceed"])
        self.assertEqual(sb.uploads[11]["status"], "pending_review")

    def test_uploaded_confirmed_expired_date_returns_expired(self):
        client, _ = self._build_client(
            current_user={"id": 12, "email": "u@example.com"},
            uploads_by_user={12: {"user_id": 12, "status": "pending_review"}},
        )
        resp = client.post(
            "/api/driver-licenses/verify",
            json={"scenario": "UPLOADED_CONFIRMED", "expiry_date": "2021-05-10"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "EXPIRED")
        self.assertFalse(resp.json()["can_proceed"])

    def test_invalid_or_missing_expiry_date_rejected_with_400(self):
        client, sb = self._build_client(
            current_user={"id": 13, "email": "u@example.com"},
            uploads_by_user={13: {"user_id": 13, "status": "pending_review"}},
        )
        for bad_date in (None, "", "   ", "2026-02-30", "15/08/2028", "not-a-date"):
            with self.subTest(bad_date=bad_date):
                resp = client.post(
                    "/api/driver-licenses/verify",
                    json={"scenario": "MANUAL_CONFIRMED", "expiry_date": bad_date},
                )
                self.assertEqual(resp.status_code, 400)
        self.assertEqual(sb.license_rows, [])

    def test_unauthenticated_and_missing_upload_blocked_for_new_scenarios(self):
        unauth_client, _ = self._build_client(current_user=None)
        r_unauth = unauth_client.post(
            "/api/driver-licenses/verify",
            json={"scenario": "UPLOADED_CONFIRMED", "expiry_date": "2030-08-15"},
        )
        self.assertEqual(r_unauth.status_code, 401)

        no_upload_client, sb = self._build_client(
            current_user={"id": 14, "email": "u@example.com"},
            uploads_by_user={},
        )
        for scenario in ("UPLOADED_CONFIRMED", "MANUAL_CONFIRMED"):
            with self.subTest(scenario=scenario):
                resp = no_upload_client.post(
                    "/api/driver-licenses/verify",
                    json={"scenario": scenario, "expiry_date": "2030-08-15"},
                )
                self.assertEqual(resp.status_code, 404)
        self.assertEqual(sb.license_rows, [])

    def test_demo_scenarios_still_work_and_reject_arbitrary_date(self):
        client, _ = self._build_client(
            current_user={"id": 15, "email": "u@example.com"},
            uploads_by_user={},
        )
        r_valid = client.post("/api/driver-licenses/verify", json={"scenario": "VALID_SAMPLE"})
        self.assertEqual(r_valid.status_code, 200)
        self.assertEqual(r_valid.json()["status"], "VALID")

        r_expired = client.post("/api/driver-licenses/verify", json={"scenario": "EXPIRED_SAMPLE"})
        self.assertEqual(r_expired.status_code, 200)
        self.assertEqual(r_expired.json()["status"], "EXPIRED")

        r_spoof = client.post(
            "/api/driver-licenses/verify",
            json={"scenario": "VALID_SAMPLE", "expiry_date": "2035-01-01"},
        )
        self.assertEqual(r_spoof.status_code, 422)


if __name__ == "__main__":
    unittest.main()
