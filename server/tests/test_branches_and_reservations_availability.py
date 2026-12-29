from datetime import datetime, timedelta
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo
import uuid

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from routes.branches import create_branches_router  # noqa: E402
from routes.reservations import create_reservations_router  # noqa: E402
from services.reservation_availability_service import (  # noqa: E402
    NON_BLOCKING_INITIAL_STATUS,
    check_vehicle_availability,
    evaluate_vehicle_availability,
    intervals_overlap,
)

JERUSALEM_TZ = ZoneInfo("Asia/Jerusalem")


class FakeTableQuery:
    def __init__(self, rows, table_name):
        self._rows = rows
        self._table_name = table_name
        self._filters = []
        self._order_col = None
        self._limit = None

    def select(self, _columns: str):
        return self

    def eq(self, column: str, value):
        self._filters.append((column, value))
        return self

    def order(self, column: str):
        self._order_col = column
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def insert(self, _data):
        raise AssertionError(f"Unexpected write/insert on {self._table_name} during availability check")

    def update(self, _data):
        raise AssertionError(f"Unexpected update on {self._table_name} during availability check")

    def execute(self):
        matched = [
            dict(row)
            for row in self._rows
            if all(row.get(col) == val for col, val in self._filters)
        ]
        if self._order_col:
            matched.sort(key=lambda r: str(r.get(self._order_col) or ""))
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=matched)


class FakeSupabase:
    def __init__(self, vehicles=None, branches=None, reservations=None):
        self.tables = {
            "vehicles": list(vehicles or []),
            "branches": list(branches or []),
            "reservations": list(reservations or []),
        }

    def table(self, name: str):
        assert name in self.tables, f"Unexpected table: {name}"
        return FakeTableQuery(self.tables[name], name)


class TestBranchesAndAvailability(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 29, 12, 0, tzinfo=JERUSALEM_TZ)
        self.future_start = self.now + timedelta(hours=2)
        self.future_end = self.now + timedelta(hours=26)

        self.vehicle_available_hybrid = str(uuid.uuid4())
        self.vehicle_available_station = str(uuid.uuid4())
        self.vehicle_preparing = str(uuid.uuid4())
        self.vehicle_free_floating = str(uuid.uuid4())

        self.branch_tlv = str(uuid.uuid4())
        self.branch_haifa = str(uuid.uuid4())
        self.branch_inactive = str(uuid.uuid4())

        self.vehicles = [
            {"id": self.vehicle_available_hybrid, "status": "available", "rental_model": "hybrid"},
            {"id": self.vehicle_available_station, "status": "available", "rental_model": "station_based"},
            {"id": self.vehicle_preparing, "status": "preparing", "rental_model": "hybrid"},
            {"id": self.vehicle_free_floating, "status": "available", "rental_model": "free_floating"},
        ]
        self.branches = [
            {"id": self.branch_tlv, "name": "סניף הדגמה – תל אביב", "address": "תל אביב", "is_active": True},
            {"id": self.branch_haifa, "name": "סניף הדגמה – חיפה", "address": "חיפה", "is_active": True},
            {"id": self.branch_inactive, "name": "סניף הדגמה – לא פעיל", "address": "באר שבע", "is_active": False},
        ]
        self.reservations = [
            {
                "id": str(uuid.uuid4()),
                "vehicle_id": self.vehicle_available_hybrid,
                "status": NON_BLOCKING_INITIAL_STATUS,
                "start_datetime": (self.future_start + timedelta(hours=1)).isoformat(),
                "end_datetime": (self.future_end - timedelta(hours=1)).isoformat(),
            }
        ]
        self.sb = FakeSupabase(
            vehicles=self.vehicles,
            branches=self.branches,
            reservations=self.reservations,
        )

        self.app = FastAPI()

        def fake_current_user():
            return {"id": 1, "email": "customer@example.com"}

        self.app.include_router(create_branches_router(self.sb, fake_current_user))
        self.app.include_router(create_reservations_router(self.sb, fake_current_user))
        self.client = TestClient(self.app)

    def _check_payload(self, **overrides):
        body = {
            "vehicle_id": self.vehicle_available_hybrid,
            "pickup_branch_id": self.branch_tlv,
            "return_branch_id": self.branch_haifa,
            "start_datetime": self.future_start.isoformat(),
            "end_datetime": self.future_end.isoformat(),
        }
        body.update(overrides)
        with patch(
            "services.reservation_availability_service.get_jerusalem_now",
            return_value=self.now,
        ):
            return self.client.post("/api/reservations/check-availability", json=body)

    def test_get_active_branches_only(self):
        resp = self.client.get("/api/branches")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data), 2)
        returned_ids = {b["id"] for b in data}
        self.assertEqual(returned_ids, {self.branch_tlv, self.branch_haifa})
        self.assertNotIn(self.branch_inactive, returned_ids)
        self.assertTrue(all(set(b.keys()) == {"id", "name", "address"} for b in data))

    def test_unauthenticated_requests_rejected_401(self):
        unauth_app = FastAPI()

        def reject_unauth():
            raise HTTPException(status_code=401, detail="נדרשת התחברות")

        unauth_app.include_router(create_branches_router(self.sb, reject_unauth))
        unauth_app.include_router(create_reservations_router(self.sb, reject_unauth))
        unauth_client = TestClient(unauth_app)

        self.assertEqual(unauth_client.get("/api/branches").status_code, 401)
        self.assertEqual(
            unauth_client.post(
                "/api/reservations/check-availability",
                json={
                    "vehicle_id": self.vehicle_available_hybrid,
                    "pickup_branch_id": self.branch_tlv,
                    "return_branch_id": self.branch_tlv,
                    "start_datetime": self.future_start.isoformat(),
                    "end_datetime": self.future_end.isoformat(),
                },
            ).status_code,
            401,
        )

    def test_vehicle_not_found(self):
        resp = self._check_payload(vehicle_id=str(uuid.uuid4()))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["is_available"])
        self.assertEqual(data["reason_code"], "VEHICLE_NOT_FOUND")

    def test_vehicle_not_in_available_status(self):
        for non_available_status in ("preparing", "rented", "maintenance", "inactive"):
            with self.subTest(status=non_available_status):
                res = evaluate_vehicle_availability(
                    vehicle={"id": "v1", "status": non_available_status, "rental_model": "hybrid"},
                    pickup_branch={"id": "b1", "is_active": True},
                    return_branch={"id": "b1", "is_active": True},
                    start_datetime=self.future_start,
                    end_datetime=self.future_end,
                    now=self.now,
                )
                self.assertFalse(res["is_available"])
                self.assertEqual(res["reason_code"], "VEHICLE_STATUS_UNAVAILABLE")

        resp = self._check_payload(vehicle_id=self.vehicle_preparing)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["is_available"])
        self.assertEqual(resp.json()["reason_code"], "VEHICLE_STATUS_UNAVAILABLE")

    def test_vehicle_free_floating_cannot_be_reserved(self):
        resp = self._check_payload(vehicle_id=self.vehicle_free_floating)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["is_available"])
        self.assertEqual(data["reason_code"], "VEHICLE_RENTAL_MODEL_NOT_SUPPORTED")

    def test_missing_or_inactive_branches(self):
        resp_missing_pickup = self._check_payload(pickup_branch_id=str(uuid.uuid4()))
        self.assertEqual(resp_missing_pickup.status_code, 200)
        self.assertFalse(resp_missing_pickup.json()["is_available"])
        self.assertEqual(resp_missing_pickup.json()["reason_code"], "PICKUP_BRANCH_UNAVAILABLE")

        resp_inactive_pickup = self._check_payload(pickup_branch_id=self.branch_inactive)
        self.assertEqual(resp_inactive_pickup.status_code, 200)
        self.assertFalse(resp_inactive_pickup.json()["is_available"])
        self.assertEqual(resp_inactive_pickup.json()["reason_code"], "PICKUP_BRANCH_UNAVAILABLE")

        resp_inactive_return = self._check_payload(return_branch_id=self.branch_inactive)
        self.assertEqual(resp_inactive_return.status_code, 200)
        self.assertFalse(resp_inactive_return.json()["is_available"])
        self.assertEqual(resp_inactive_return.json()["reason_code"], "RETURN_BRANCH_UNAVAILABLE")

    def test_start_datetime_in_past(self):
        past_start = self.now - timedelta(minutes=5)
        resp = self._check_payload(start_datetime=past_start.isoformat())
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["is_available"])
        self.assertEqual(data["reason_code"], "START_IN_PAST")

    def test_end_datetime_not_after_start_datetime(self):
        resp_equal = self._check_payload(end_datetime=self.future_start.isoformat())
        self.assertEqual(resp_equal.status_code, 200)
        self.assertFalse(resp_equal.json()["is_available"])
        self.assertEqual(resp_equal.json()["reason_code"], "INVALID_DATE_RANGE")

        resp_before = self._check_payload(end_datetime=(self.future_start - timedelta(hours=1)).isoformat())
        self.assertEqual(resp_before.status_code, 200)
        self.assertFalse(resp_before.json()["is_available"])
        self.assertEqual(resp_before.json()["reason_code"], "INVALID_DATE_RANGE")

    def test_valid_vehicle_and_pending_completion_does_not_block(self):
        # יש בקשת PENDING_COMPLETION חופפת בתוך self.reservations, והיא אינה חוסמת
        resp_hybrid = self._check_payload(vehicle_id=self.vehicle_available_hybrid)
        self.assertEqual(resp_hybrid.status_code, 200)
        data = resp_hybrid.json()
        self.assertTrue(data["is_available"])
        self.assertEqual(data["reason_code"], "AVAILABLE")
        self.assertEqual(len(self.sb.tables["reservations"]), 1)

        # גם station_based וגם החזרה באותו סניף תקינים
        resp_station = self._check_payload(
            vehicle_id=self.vehicle_available_station,
            return_branch_id=self.branch_tlv,
        )
        self.assertEqual(resp_station.status_code, 200)
        self.assertTrue(resp_station.json()["is_available"])
        self.assertEqual(resp_station.json()["reason_code"], "AVAILABLE")

    def test_future_blocking_status_interval_overlap_semantics(self):
        s1 = self.future_start
        e1 = self.future_end
        # חפיפה חלקית
        self.assertTrue(intervals_overlap(s1, e1, s1 + timedelta(hours=2), e1 + timedelta(hours=2)))
        # גב-אל-גב (end == start) אינו חופף
        self.assertFalse(intervals_overlap(s1, e1, e1, e1 + timedelta(hours=4)))

        blocking_res = check_vehicle_availability(
            supabase=self.sb,
            vehicle_id=self.vehicle_available_hybrid,
            pickup_branch_id=self.branch_tlv,
            return_branch_id=self.branch_haifa,
            start_datetime=self.future_start,
            end_datetime=self.future_end,
            now=self.now,
            blocking_statuses=(NON_BLOCKING_INITIAL_STATUS,),  # מדמה הוספת סטטוס חוסם בעתיד
        )
        self.assertFalse(blocking_res["is_available"])
        self.assertEqual(blocking_res["reason_code"], "RESERVATION_CONFLICT")

    def test_extra_forbidden_fields_return_422(self):
        resp = self._check_payload(user_id=999)
        self.assertEqual(resp.status_code, 422)


if __name__ == "__main__":
    unittest.main()
