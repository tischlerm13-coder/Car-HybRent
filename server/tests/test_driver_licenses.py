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


if __name__ == "__main__":
    unittest.main()
