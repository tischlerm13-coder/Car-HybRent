from datetime import datetime, timezone
import sys
from pathlib import Path
import unittest
import uuid

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from fastapi import HTTPException  # noqa: E402
from postgrest.exceptions import APIError  # noqa: E402

from routes.driver_licenses import DriverLicenseVerifyRequest, create_driver_licenses_router  # noqa: E402
from routes.notifications import create_notifications_router  # noqa: E402
from services.driver_license_service import LicenseScenario  # noqa: E402
from services.eligibility_service import (  # noqa: E402
    evaluate_initial_rental_eligibility,
    sync_rental_eligibility,
)
from services.notification_service import (  # noqa: E402
    INITIAL_ELIGIBILITY_MESSAGE,
    NOTIFICATION_TYPE_INITIAL_ELIGIBILITY,
)


class FakeRes:
    def __init__(self, data):
        self.data = data


class FakeTable:
    def __init__(self, rows, table_name, fail_notifications=False):
        self.rows = rows
        self.table_name = table_name
        self.fail_notifications = fail_notifications
        self._op = None
        self._filters = []
        self._insert = None
        self._updates = None
        self._order_col = None
        self._order_desc = False
        self._limit = None

    def select(self, cols):
        self._op = "select"
        return self

    def insert(self, data):
        self._op = "insert"
        self._insert = dict(data)
        return self

    def update(self, data):
        self._op = "update"
        self._updates = dict(data)
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def is_(self, col, val):
        self._filters.append(("is_null" if val == "null" else "eq", col, None if val == "null" else val))
        return self

    def order(self, col, desc=False):
        self._order_col = col
        self._order_desc = desc
        return self

    def limit(self, n):
        self._limit = n
        return self

    def _matches(self, row):
        for kind, col, val in self._filters:
            if kind == "is_null":
                if row.get(col) is not None:
                    return False
            elif row.get(col) != val:
                return False
        return True

    def execute(self):
        if self.fail_notifications and self.table_name == "notifications":
            raise APIError(
                {
                    "code": "42P01",
                    "message": 'relation "public.notifications" does not exist',
                }
            )

        if self._op == "select":
            out = [dict(r) for r in self.rows if self._matches(r)]
            if self._order_col:
                out.sort(key=lambda r: r.get(self._order_col) or "", reverse=self._order_desc)
            if self._limit is not None:
                out = out[: self._limit]
            return FakeRes(out)

        if self._op == "insert":
            row = dict(self._insert)
            row.setdefault("id", str(uuid.uuid4()))
            now_iso = datetime.now(timezone.utc).isoformat()
            if self.table_name == "driver_licenses":
                row.setdefault("checked_at", now_iso)
            else:
                row.setdefault("created_at", now_iso)
                row.setdefault("read_at", None)
                row.setdefault("is_active", True)
                # סימולציה של האינדקס הייחודי החלקי WHERE is_read = FALSE AND is_active = TRUE
                if row.get("is_active") is True and row.get("is_read") is False:
                    for existing in self.rows:
                        if (
                            existing.get("user_id") == row.get("user_id")
                            and existing.get("type") == row.get("type")
                            and (existing.get("process_key") or "") == (row.get("process_key") or "")
                            and existing.get("is_active") is True
                            and existing.get("is_read") is False
                        ):
                            raise APIError(
                                {
                                    "code": "23505",
                                    "message": "duplicate key value violates unique constraint",
                                }
                            )
            self.rows.append(row)
            return FakeRes([dict(row)])

        if self._op == "update":
            updated = []
            for r in self.rows:
                if self._matches(r):
                    r.update(self._updates)
                    updated.append(dict(r))
            return FakeRes(updated)

        raise AssertionError(f"Unsupported op: {self._op}")


class FakeSupabase:
    def __init__(self, fail_notifications=False):
        self.tables = {
            "driver_licenses": [],
            "driver_license_uploads": [],
            "notifications": [],
        }
        self.fail_notifications = fail_notifications

    def table(self, name):
        return FakeTable(self.tables[name], name, fail_notifications=self.fail_notifications)


class TestEligibilityAndNotifications(unittest.TestCase):
    def setUp(self):
        self.sb = FakeSupabase()
        self.u1 = {"id": 1, "email": "u1@example.com"}
        self.u2 = {"id": 2, "email": "u2@example.com"}

    def test_eligibility_transition_and_no_duplicates_on_repeated_valid_checks(self):
        dl_router = create_driver_licenses_router(self.sb, lambda: None)
        notif_router = create_notifications_router(self.sb, lambda: None)
        verify_fn = dl_router.routes[0].endpoint
        get_notifs_fn = notif_router.routes[0].endpoint

        # 1. Expired license -> not eligible, no notification
        res_exp = verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.EXPIRED_SAMPLE), current_user=self.u1)
        self.assertFalse(res_exp["can_proceed"])
        self.assertEqual(get_notifs_fn(current_user=self.u1)["unread_count"], 0)

        # 2. Valid license -> transitions to eligible, creates 1 notification
        res_val1 = verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=self.u1)
        self.assertTrue(res_val1["can_proceed"])
        notifs = get_notifs_fn(current_user=self.u1)
        self.assertEqual(notifs["unread_count"], 1)
        self.assertEqual(len(notifs["notifications"]), 1)
        self.assertEqual(notifs["notifications"][0]["message"], INITIAL_ELIGIBILITY_MESSAGE)
        self.assertEqual(notifs["notifications"][0]["action_path"], "/book-car")
        self.assertEqual(notifs["notifications"][0]["type"], NOTIFICATION_TYPE_INITIAL_ELIGIBILITY)

        # 3. Repeated valid license check -> no duplicate notification
        verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=self.u1)
        notifs_after = get_notifs_fn(current_user=self.u1)
        self.assertEqual(len(notifs_after["notifications"]), 1)
        self.assertEqual(notifs_after["unread_count"], 1)

    def test_future_process_keys_can_create_separate_notifications(self):
        self.sb.table("driver_licenses").insert(
            {
                "user_id": 1,
                "scenario": "VALID_SAMPLE",
                "expiry_date": "2027-12-24",
                "status": "VALID",
                "can_proceed": True,
                "checked_at": "2026-12-24T08:00:00+00:00",
            }
        ).execute()

        n1 = sync_rental_eligibility(self.sb, 1, process_key="rental_101")
        n1_dup = sync_rental_eligibility(self.sb, 1, process_key="rental_101")
        n2 = sync_rental_eligibility(self.sb, 1, process_key="rental_202")

        self.assertIsNotNone(n1)
        self.assertIsNone(n1_dup)
        self.assertIsNotNone(n2)
        self.assertEqual(len(self.sb.tables["notifications"]), 2)

    def test_mark_read_and_404_for_other_user_or_missing(self):
        dl_router = create_driver_licenses_router(self.sb, lambda: None)
        notif_router = create_notifications_router(self.sb, lambda: None)
        verify_fn = dl_router.routes[0].endpoint
        get_notifs_fn = notif_router.routes[0].endpoint
        mark_read_fn = notif_router.routes[1].endpoint

        verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=self.u1)
        notif_id = get_notifs_fn(current_user=self.u1)["notifications"][0]["id"]

        # Another user attempting to mark u1's notification as read must get 404 (not 403)
        with self.assertRaises(HTTPException) as ctx:
            mark_read_fn(notif_id, current_user=self.u2)
        self.assertEqual(ctx.exception.status_code, 404)

        # Invalid UUID returns 400
        with self.assertRaises(HTTPException) as ctx_bad:
            mark_read_fn("not-a-uuid", current_user=self.u1)
        self.assertEqual(ctx_bad.exception.status_code, 400)

        # Owner marks notification as read
        read_res = mark_read_fn(notif_id, current_user=self.u1)
        self.assertTrue(read_res["notification"]["is_read"])
        self.assertIsNotNone(read_res["notification"]["read_at"])
        self.assertEqual(read_res["unread_count"], 0)

    def test_license_verification_succeeds_even_if_notifications_table_missing(self):
        sb_failing = FakeSupabase(fail_notifications=True)
        dl_router = create_driver_licenses_router(sb_failing, lambda: None)
        verify_fn = dl_router.routes[0].endpoint

        with self.assertLogs("services.eligibility_service", level="WARNING") as logs:
            res = verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=self.u1)

        self.assertEqual(res["status"], "VALID")
        self.assertTrue(res["can_proceed"])
        self.assertEqual(len(sb_failing.tables["driver_licenses"]), 1)
        self.assertTrue(any("Failed to evaluate eligibility" in msg for msg in logs.output))

    def test_evaluate_initial_rental_eligibility_criteria_list(self):
        self.assertFalse(evaluate_initial_rental_eligibility(self.sb, 1)["is_eligible"])
        self.sb.table("driver_licenses").insert(
            {
                "user_id": 1,
                "scenario": "VALID_SAMPLE",
                "expiry_date": "2027-12-24",
                "status": "VALID",
                "can_proceed": True,
                "checked_at": "2026-12-24T08:00:00+00:00",
            }
        ).execute()
        res = evaluate_initial_rental_eligibility(self.sb, 1)
        self.assertTrue(res["is_eligible"])
        self.assertTrue(res["became_eligible"])
        self.assertEqual(res["criteria_evaluated"], ["driver_license_expiration"])

    def test_valid_expired_valid_repeated_valid_lifecycle(self):
        dl_router = create_driver_licenses_router(self.sb, lambda: None)
        notif_router = create_notifications_router(self.sb, lambda: None)
        verify_fn = dl_router.routes[0].endpoint
        get_notifs_fn = notif_router.routes[0].endpoint
        mark_read_fn = notif_router.routes[1].endpoint

        # 1. VALID -> התראה פעילה אחת שלא נקראה
        verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=self.u1)
        res1 = get_notifs_fn(current_user=self.u1)
        self.assertEqual(res1["unread_count"], 1)
        self.assertEqual(len(res1["notifications"]), 1)
        first_id = res1["notifications"][0]["id"]
        self.assertTrue(res1["notifications"][0]["is_active"])
        self.assertFalse(res1["notifications"][0]["is_read"])

        # 2. EXPIRED -> ההתראה הקודמת הופכת ללא פעילה אך נשמרת במסד, ואינה מוחזרת ב-GET
        verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.EXPIRED_SAMPLE), current_user=self.u1)
        res2 = get_notifs_fn(current_user=self.u1)
        self.assertEqual(res2["unread_count"], 0)
        self.assertEqual(res2["notifications"], [])
        self.assertEqual(len(self.sb.tables["notifications"]), 1)
        self.assertFalse(self.sb.tables["notifications"][0]["is_active"])
        self.assertFalse(self.sb.tables["notifications"][0]["is_read"])

        # ניסיון לסמן כנקרא התראה לא פעילה מחזיר 404
        with self.assertRaises(HTTPException) as ctx_inactive:
            mark_read_fn(first_id, current_user=self.u1)
        self.assertEqual(ctx_inactive.exception.status_code, 404)

        # 3. VALID מחדש -> נוצרת התראה פעילה חדשה שלא נקראה, והישנה נשמרת בהיסטוריה
        verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=self.u1)
        res3 = get_notifs_fn(current_user=self.u1)
        self.assertEqual(res3["unread_count"], 1)
        self.assertEqual(len(res3["notifications"]), 1)
        second_id = res3["notifications"][0]["id"]
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(len(self.sb.tables["notifications"]), 2)
        self.assertFalse(self.sb.tables["notifications"][0]["is_active"])
        self.assertTrue(self.sb.tables["notifications"][1]["is_active"])

        # 4. VALID חוזר ללא EXPIRED ביניהם -> לא נוצרת התראה נוספת
        verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=self.u1)
        res4 = get_notifs_fn(current_user=self.u1)
        self.assertEqual(res4["unread_count"], 1)
        self.assertEqual(len(res4["notifications"]), 1)
        self.assertEqual(len(self.sb.tables["notifications"]), 2)

    def test_expired_deactivates_already_read_notification_too(self):
        dl_router = create_driver_licenses_router(self.sb, lambda: None)
        notif_router = create_notifications_router(self.sb, lambda: None)
        verify_fn = dl_router.routes[0].endpoint
        get_notifs_fn = notif_router.routes[0].endpoint
        mark_read_fn = notif_router.routes[1].endpoint

        verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=self.u1)
        notif_id = get_notifs_fn(current_user=self.u1)["notifications"][0]["id"]
        mark_read_fn(notif_id, current_user=self.u1)
        self.assertEqual(get_notifs_fn(current_user=self.u1)["unread_count"], 0)

        # גם התראה שכבר נקראה הופכת ללא פעילה כאשר הלקוח מקבל EXPIRED
        verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.EXPIRED_SAMPLE), current_user=self.u1)
        after_expired = get_notifs_fn(current_user=self.u1)
        self.assertEqual(after_expired["notifications"], [])
        self.assertEqual(after_expired["unread_count"], 0)
        self.assertFalse(self.sb.tables["notifications"][0]["is_active"])
        self.assertTrue(self.sb.tables["notifications"][0]["is_read"])

    def test_pending_review_uploaded_license_does_not_grant_eligibility_or_notification(self):
        dl_router = create_driver_licenses_router(self.sb, lambda: None)
        notif_router = create_notifications_router(self.sb, lambda: None)
        verify_fn = dl_router.routes[0].endpoint
        get_notifs_fn = notif_router.routes[0].endpoint

        self.sb.table("driver_license_uploads").insert(
            {"user_id": self.u1["id"], "status": "pending_review"}
        ).execute()

        for scenario in (LicenseScenario.UPLOADED_CONFIRMED, LicenseScenario.MANUAL_CONFIRMED):
            with self.subTest(scenario=scenario):
                res = verify_fn(
                    DriverLicenseVerifyRequest(scenario=scenario, expiry_date="2030-08-15"),
                    current_user=self.u1,
                )
                self.assertEqual(res["status"], "VALID")
                self.assertTrue(res["can_proceed"])
                self.assertEqual(res["document_status"], "pending_review")

        assessment = evaluate_initial_rental_eligibility(self.sb, self.u1["id"])
        self.assertFalse(assessment["is_eligible"])
        self.assertFalse(assessment["became_eligible"])
        self.assertEqual(
            assessment["criteria_evaluated"],
            ["driver_license_expiration", "driver_license_document_approval"],
        )
        self.assertEqual(get_notifs_fn(current_user=self.u1)["unread_count"], 0)
        self.assertEqual(self.sb.tables["driver_license_uploads"][0]["status"], "pending_review")

    def test_uploaded_license_becomes_eligible_only_after_admin_approval(self):
        dl_router = create_driver_licenses_router(self.sb, lambda: None)
        notif_router = create_notifications_router(self.sb, lambda: None)
        verify_fn = dl_router.routes[0].endpoint
        get_notifs_fn = notif_router.routes[0].endpoint

        self.sb.table("driver_license_uploads").insert(
            {"user_id": self.u1["id"], "status": "pending_review"}
        ).execute()
        verify_fn(
            DriverLicenseVerifyRequest(
                scenario=LicenseScenario.UPLOADED_CONFIRMED,
                expiry_date="2030-08-15",
            ),
            current_user=self.u1,
        )
        self.assertEqual(get_notifs_fn(current_user=self.u1)["unread_count"], 0)

        # אישור מנהלי נפרד למסמך
        self.sb.table("driver_license_uploads").update({"status": "approved"}).eq(
            "user_id", self.u1["id"]
        ).execute()
        assessment = evaluate_initial_rental_eligibility(self.sb, self.u1["id"])
        self.assertTrue(assessment["is_eligible"])

    def test_pending_uploaded_check_deactivates_previous_demo_eligibility_notification(self):
        dl_router = create_driver_licenses_router(self.sb, lambda: None)
        notif_router = create_notifications_router(self.sb, lambda: None)
        verify_fn = dl_router.routes[0].endpoint
        get_notifs_fn = notif_router.routes[0].endpoint

        verify_fn(DriverLicenseVerifyRequest(scenario=LicenseScenario.VALID_SAMPLE), current_user=self.u1)
        self.assertEqual(get_notifs_fn(current_user=self.u1)["unread_count"], 1)

        self.sb.table("driver_license_uploads").insert(
            {"user_id": self.u1["id"], "status": "pending_review"}
        ).execute()
        verify_fn(
            DriverLicenseVerifyRequest(
                scenario=LicenseScenario.UPLOADED_CONFIRMED,
                expiry_date="2030-08-15",
            ),
            current_user=self.u1,
        )
        self.assertEqual(get_notifs_fn(current_user=self.u1)["unread_count"], 0)
        self.assertEqual(get_notifs_fn(current_user=self.u1)["notifications"], [])
        self.assertFalse(self.sb.tables["notifications"][0]["is_active"])


if __name__ == "__main__":
    unittest.main()
