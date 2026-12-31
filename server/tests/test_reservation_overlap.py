from datetime import datetime, timedelta, timezone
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

from services.reservation_availability_service import (  # noqa: E402
    BLOCKING_RESERVATION_STATUSES,
    has_overlapping_blocking_reservation,
    intervals_overlap,
)
from services.vehicle_search_service import (  # noqa: E402
    search_available_vehicles_by_datetime,
)

try:
    from fastapi import FastAPI  # noqa: E402
    from fastapi.testclient import TestClient  # noqa: E402
    from postgrest.exceptions import APIError  # noqa: E402
    from routes.reservations import create_reservations_router  # noqa: E402
    from routes.vehicles import create_vehicles_router  # noqa: E402

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

JERUSALEM_TZ = ZoneInfo("Asia/Jerusalem")


class FakeTableQuery:
    def __init__(self, rows, table_name, insert_error=None):
        self._rows = rows
        self._table_name = table_name
        self._insert_error = insert_error
        self._eq_filters = []
        self._in_filters = []
        self._orders = []
        self._limit = None
        self._insert_data = None

    def select(self, _columns: str):
        return self

    def eq(self, column: str, value):
        self._eq_filters.append((column, value))
        return self

    def in_(self, column: str, values):
        self._in_filters.append((column, set(values)))
        return self

    def order(self, column: str, desc: bool = False):
        self._orders.append((column, desc))
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def insert(self, data):
        self._insert_data = dict(data)
        return self

    def execute(self):
        if self._insert_data is not None:
            if self._insert_error is not None:
                raise self._insert_error
            row = {
                "id": str(uuid.uuid4()),
                "created_at": datetime.now(timezone.utc).isoformat(),
                **self._insert_data,
            }
            self._rows.append(row)
            return SimpleNamespace(data=[dict(row)])

        rows = [dict(r) for r in self._rows]
        for col, val in self._eq_filters:
            rows = [r for r in rows if r.get(col) == val]
        for col, allowed in self._in_filters:
            rows = [r for r in rows if r.get(col) in allowed]
        for col, desc in reversed(self._orders):
            rows.sort(key=lambda r: str(r.get(col) or ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        return SimpleNamespace(data=rows)


class FakeSupabase:
    def __init__(self, vehicles=None, branches=None, reservations=None, reservation_insert_error=None):
        self.tables = {
            "vehicles": list(vehicles or []),
            "branches": list(branches or []),
            "reservations": list(reservations or []),
        }
        self.reservation_insert_error = reservation_insert_error

    def table(self, name: str):
        assert name in self.tables, f"Unexpected table: {name}"
        insert_error = self.reservation_insert_error if name == "reservations" else None
        return FakeTableQuery(self.tables[name], name, insert_error=insert_error)


def _make_vehicle(make, model, status="available", rental_model="hybrid"):
    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "id": str(uuid.uuid4()),
        "license_plate": str(uuid.uuid4().int % 90000000 + 10000000)[:8],
        "make": make,
        "model": model,
        "year": 2025,
        "category_id": str(uuid.uuid4()),
        "propulsion_type": "hybrid",
        "rental_model": rental_model,
        "status": status,
        "home_branch_id": None,
        "activity_zone_id": None,
        "created_at": now_iso,
        "updated_at": now_iso,
    }


def _make_reservation(vehicle_id, status, start_dt, end_dt):
    return {
        "id": str(uuid.uuid4()),
        "user_id": 1,
        "vehicle_id": vehicle_id,
        "pickup_branch_id": str(uuid.uuid4()),
        "return_branch_id": str(uuid.uuid4()),
        "status": status,
        "start_datetime": start_dt.isoformat(),
        "end_datetime": end_dt.isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


class TestReservationOverlapLogic(unittest.TestCase):
    def setUp(self):
        self.req_start = datetime(2027, 2, 10, 10, 0, tzinfo=JERUSALEM_TZ)
        self.req_end = datetime(2027, 2, 12, 10, 0, tzinfo=JERUSALEM_TZ)

    def test_overlap_cases(self):
        cases = [
            ("exact full overlap", self.req_start, self.req_end, True),
            (
                "partial overlap at start",
                self.req_start - timedelta(hours=3),
                self.req_start + timedelta(hours=3),
                True,
            ),
            (
                "partial overlap at end",
                self.req_end - timedelta(hours=3),
                self.req_end + timedelta(hours=3),
                True,
            ),
            (
                "existing fully contains requested",
                self.req_start - timedelta(hours=12),
                self.req_end + timedelta(hours=12),
                True,
            ),
            (
                "requested fully contains existing",
                self.req_start + timedelta(hours=2),
                self.req_end - timedelta(hours=2),
                True,
            ),
            (
                "adjacent before (existing_end == requested_start)",
                self.req_start - timedelta(hours=5),
                self.req_start,
                False,
            ),
            (
                "adjacent after (existing_start == requested_end)",
                self.req_end,
                self.req_end + timedelta(hours=5),
                False,
            ),
        ]
        for label, ex_start, ex_end, expected in cases:
            with self.subTest(case=label):
                self.assertEqual(
                    intervals_overlap(ex_start, ex_end, self.req_start, self.req_end),
                    expected,
                )
                for blocking_status in BLOCKING_RESERVATION_STATUSES:
                    rows = [_make_reservation("v1", blocking_status, ex_start, ex_end)]
                    self.assertEqual(
                        has_overlapping_blocking_reservation(rows, self.req_start, self.req_end),
                        expected,
                    )

    def test_non_blocking_statuses_do_not_conflict(self):
        for non_blocking_status in ("PENDING_COMPLETION", "CANCELLED", "COMPLETED"):
            with self.subTest(status=non_blocking_status):
                rows = [
                    _make_reservation("v1", non_blocking_status, self.req_start, self.req_end)
                ]
                self.assertFalse(
                    has_overlapping_blocking_reservation(rows, self.req_start, self.req_end)
                )

    def test_utc_vs_jerusalem_boundary_exact_match_allowed(self):
        # 2027-02-10T10:00:00+02:00 == 2027-02-10T08:00:00Z
        rows = [
            _make_reservation(
                "v1",
                "CONFIRMED",
                datetime(2027, 2, 10, 6, 0, tzinfo=timezone.utc),
                datetime(2027, 2, 10, 8, 0, tzinfo=timezone.utc),
            )
        ]
        self.assertFalse(
            has_overlapping_blocking_reservation(rows, self.req_start, self.req_end)
        )


@unittest.skipUnless(HAS_FASTAPI, "FastAPI/TestClient are installed inside the Docker container")
class TestReservationOverlapEndpoints(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 2, 1, 9, 0, tzinfo=JERUSALEM_TZ)
        self.req_start = datetime(2027, 2, 10, 10, 0, tzinfo=JERUSALEM_TZ)
        self.req_end = datetime(2027, 2, 12, 10, 0, tzinfo=JERUSALEM_TZ)

        self.branch_tlv = str(uuid.uuid4())
        self.v_blocked = _make_vehicle("Toyota", "Corolla")
        self.v_completed = _make_vehicle("Mazda", "3")
        self.v_cancelled = _make_vehicle("Hyundai", "Ioniq")
        self.v_adjacent = _make_vehicle("Kia", "Niro")

        self.branches = [
            {"id": self.branch_tlv, "name": "תל אביב", "address": "תל אביב", "is_active": True}
        ]
        self.vehicles = [self.v_blocked, self.v_completed, self.v_cancelled, self.v_adjacent]
        self.reservations = [
            _make_reservation(self.v_blocked["id"], "CONFIRMED", self.req_start, self.req_end),
            _make_reservation(self.v_completed["id"], "COMPLETED", self.req_start, self.req_end),
            _make_reservation(self.v_cancelled["id"], "CANCELLED", self.req_start, self.req_end),
            _make_reservation(
                self.v_adjacent["id"],
                "ACTIVE",
                self.req_start - timedelta(hours=6),
                self.req_start,
            ),
            _make_reservation(
                self.v_adjacent["id"],
                "CONFIRMED",
                self.req_end,
                self.req_end + timedelta(hours=6),
            ),
        ]

    def _build_client(self, reservation_insert_error=None):
        sb = FakeSupabase(
            vehicles=self.vehicles,
            branches=self.branches,
            reservations=self.reservations,
            reservation_insert_error=reservation_insert_error,
        )
        app = FastAPI()
        user = lambda: {"id": 7, "email": "driver@example.com"}
        app.include_router(create_reservations_router(sb, user))
        app.include_router(create_vehicles_router(sb, user))
        return TestClient(app), sb

    def test_search_filters_confirmed_but_keeps_cancelled_completed_and_adjacent(self):
        client, _ = self._build_client()
        with patch("services.vehicle_search_service.get_jerusalem_now", return_value=self.now):
            resp = client.get(
                "/api/vehicles/search-by-datetime",
                params={
                    "start_datetime": self.req_start.isoformat(),
                    "end_datetime": self.req_end.isoformat(),
                },
            )
        self.assertEqual(resp.status_code, 200)
        returned_ids = {item["id"] for item in resp.json()}
        self.assertEqual(
            returned_ids,
            {self.v_completed["id"], self.v_cancelled["id"], self.v_adjacent["id"]},
        )
        self.assertNotIn(self.v_blocked["id"], returned_ids)

    def test_search_rejects_invalid_range(self):
        client, _ = self._build_client()
        with patch("services.vehicle_search_service.get_jerusalem_now", return_value=self.now):
            resp = client.get(
                "/api/vehicles/search-by-datetime",
                params={
                    "start_datetime": self.req_end.isoformat(),
                    "end_datetime": self.req_start.isoformat(),
                },
            )
        self.assertEqual(resp.status_code, 422)

    def test_create_reservation_returns_409_on_precheck_overlap(self):
        client, sb = self._build_client()
        initial_count = len(sb.tables["reservations"])
        with patch("services.reservation_availability_service.get_jerusalem_now", return_value=self.now):
            resp = client.post(
                "/api/reservations",
                json={
                    "vehicle_id": self.v_blocked["id"],
                    "pickup_branch_id": self.branch_tlv,
                    "return_branch_id": self.branch_tlv,
                    "start_datetime": (self.req_start + timedelta(hours=1)).isoformat(),
                    "end_datetime": (self.req_end - timedelta(hours=1)).isoformat(),
                },
            )
        self.assertEqual(resp.status_code, 409)
        self.assertIn("אינו זמין", resp.json()["detail"])
        self.assertEqual(len(sb.tables["reservations"]), initial_count)

    def test_create_reservation_allowed_with_adjacent_or_cancelled_or_completed(self):
        client, _ = self._build_client()
        for vehicle in (self.v_adjacent, self.v_cancelled, self.v_completed):
            with self.subTest(vehicle_id=vehicle["id"]):
                with patch("services.reservation_availability_service.get_jerusalem_now", return_value=self.now):
                    resp = client.post(
                        "/api/reservations",
                        json={
                            "vehicle_id": vehicle["id"],
                            "pickup_branch_id": self.branch_tlv,
                            "return_branch_id": self.branch_tlv,
                            "start_datetime": self.req_start.isoformat(),
                            "end_datetime": self.req_end.isoformat(),
                        },
                    )
                self.assertEqual(resp.status_code, 201)

    def test_create_reservation_maps_db_23P01_race_condition_to_409(self):
        db_overlap_error = APIError(
            {
                "code": "23P01",
                "message": (
                    'conflicting key value violates exclusion constraint '
                    '"excl_reservations_no_overlap_blocking"'
                ),
            }
        )
        client, _ = self._build_client(reservation_insert_error=db_overlap_error)
        with patch("services.reservation_availability_service.get_jerusalem_now", return_value=self.now):
            resp = client.post(
                "/api/reservations",
                json={
                    "vehicle_id": self.v_completed["id"],
                    "pickup_branch_id": self.branch_tlv,
                    "return_branch_id": self.branch_tlv,
                    "start_datetime": self.req_start.isoformat(),
                    "end_datetime": self.req_end.isoformat(),
                },
            )
        self.assertEqual(resp.status_code, 409)
        self.assertIn("חופפת", resp.json()["detail"])


if __name__ == "__main__":
    unittest.main()
