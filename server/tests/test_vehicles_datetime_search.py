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

from routes.vehicles import create_vehicles_router  # noqa: E402
from services.vehicle_search_service import (  # noqa: E402
    InvalidDateTimeRangeError,
    search_available_vehicles_by_datetime,
    validate_search_datetime_range,
)

JERUSALEM_TZ = ZoneInfo("Asia/Jerusalem")


class FakeTableQuery:
    def __init__(self, rows, table_name):
        self._rows = rows
        self._table_name = table_name
        self._eq_filters = []
        self._in_filters = []
        self._ilike_filter = None
        self._orders = []

    def select(self, _columns: str):
        return self

    def eq(self, column: str, value):
        self._eq_filters.append((column, value))
        return self

    def in_(self, column: str, values):
        self._in_filters.append((column, set(values)))
        return self

    def ilike(self, column: str, pattern: str):
        # התאמה פשוטה לבדיקת תאימות search?manufacturer=
        cleaned = pattern.strip("%").lower()
        self._ilike_filter = (column, cleaned)
        return self

    def order(self, column: str, desc: bool = False):
        self._orders.append((column, desc))
        return self

    def insert(self, _data):
        raise AssertionError(f"Unexpected insert on {self._table_name} during search")

    def update(self, _data):
        raise AssertionError(f"Unexpected update on {self._table_name} during search")

    def execute(self):
        rows = [dict(r) for r in self._rows]

        for col, val in self._eq_filters:
            rows = [r for r in rows if r.get(col) == val]

        for col, allowed in self._in_filters:
            rows = [r for r in rows if r.get(col) in allowed]

        if self._ilike_filter:
            col, needle = self._ilike_filter
            rows = [
                r
                for r in rows
                if isinstance(r.get(col), str) and needle in r[col].lower()
            ]

        for col, desc in reversed(self._orders):
            rows.sort(
                key=lambda r: (
                    r.get(col).casefold()
                    if isinstance(r.get(col), str)
                    else r.get(col)
                ),
                reverse=desc,
            )

        return SimpleNamespace(data=rows)


class FakeSearchSupabase:
    def __init__(self, vehicles=None, reservations=None):
        self.tables = {
            "vehicles": list(vehicles or []),
            "reservations": list(reservations or []),
        }

    def table(self, name: str):
        assert name in self.tables, f"Unexpected table: {name}"
        return FakeTableQuery(self.tables[name], name)


def _make_vehicle(make, model, year, status, rental_model):
    now_iso = datetime.now(ZoneInfo("UTC")).isoformat()
    return {
        "id": str(uuid.uuid4()),
        "license_plate": str(uuid.uuid4().int % 90000000 + 10000000)[:8],
        "make": make,
        "model": model,
        "year": year,
        "category_id": str(uuid.uuid4()),
        "propulsion_type": "hybrid",
        "rental_model": rental_model,
        "status": status,
        "created_at": now_iso,
        "updated_at": now_iso,
    }


def _make_reservation(vehicle_id, status, start_dt, end_dt):
    return {
        "id": str(uuid.uuid4()),
        "vehicle_id": vehicle_id,
        "status": status,
        "start_datetime": start_dt.isoformat() if isinstance(start_dt, datetime) else start_dt,
        "end_datetime": end_dt.isoformat() if isinstance(end_dt, datetime) else end_dt,
    }


class TestVehicleDateTimeSearch(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 10, 9, 0, tzinfo=JERUSALEM_TZ)
        self.req_start = datetime(2027, 1, 10, 12, 0, tzinfo=JERUSALEM_TZ)
        self.req_end = datetime(2027, 1, 12, 12, 0, tzinfo=JERUSALEM_TZ)

        # רכבים זמינים לבדיקה
        self.v_free_hybrid = _make_vehicle("Toyota", "Corolla Hybrid", 2025, "available", "hybrid")
        self.v_free_station = _make_vehicle("Honda", "Civic", 2024, "available", "station_based")
        self.v_pending_only = _make_vehicle("Hyundai", "Ioniq", 2025, "available", "hybrid")
        self.v_cancelled_only = _make_vehicle("Mazda", "3", 2024, "available", "station_based")
        self.v_back_to_back = _make_vehicle("Kia", "Niro", 2025, "available", "hybrid")

        # רכבים שצריכים להיות מסוננים החוצה
        self.v_overlap_start = _make_vehicle("Ford", "Focus", 2024, "available", "hybrid")
        self.v_overlap_end = _make_vehicle("Nissan", "Qashqai", 2024, "available", "station_based")
        self.v_contained_by = _make_vehicle("Subaru", "XV", 2024, "available", "hybrid")
        self.v_contains = _make_vehicle("Skoda", "Octavia", 2025, "available", "hybrid")
        self.v_preparing = _make_vehicle("Toyota", "Yaris", 2025, "preparing", "hybrid")
        self.v_rented = _make_vehicle("Opel", "Corsa", 2024, "rented", "station_based")
        self.v_maintenance = _make_vehicle("Seat", "Ibiza", 2024, "maintenance", "hybrid")
        self.v_inactive = _make_vehicle("Fiat", "500", 2023, "inactive", "station_based")
        self.v_free_floating = _make_vehicle("Mitsubishi", "Outlander", 2024, "available", "free_floating")

        self.vehicles = [
            self.v_free_hybrid,
            self.v_free_station,
            self.v_pending_only,
            self.v_cancelled_only,
            self.v_back_to_back,
            self.v_overlap_start,
            self.v_overlap_end,
            self.v_contained_by,
            self.v_contains,
            self.v_preparing,
            self.v_rented,
            self.v_maintenance,
            self.v_inactive,
            self.v_free_floating,
        ]

        self.reservations = [
            # PENDING_COMPLETION חופף — אינו חוסם!
            _make_reservation(self.v_pending_only["id"], "PENDING_COMPLETION", self.req_start, self.req_end),
            # CANCELLED חופף — אינו חוסם!
            _make_reservation(self.v_cancelled_only["id"], "CANCELLED", self.req_start, self.req_end),
            # גב-אל-גב (מסתיים בדיוק בהתחלה + מתחיל בדיוק בסיום) — מותר!
            _make_reservation(
                self.v_back_to_back["id"],
                "CONFIRMED",
                self.req_start - timedelta(hours=5),
                self.req_start,
            ),
            _make_reservation(
                self.v_back_to_back["id"],
                "ACTIVE",
                self.req_end,
                self.req_end + timedelta(hours=5),
            ),
            # מתחיל לפני ומסתיים בתוך הטווח (CONFIRMED)
            _make_reservation(
                self.v_overlap_start["id"],
                "CONFIRMED",
                self.req_start - timedelta(hours=4),
                self.req_start + timedelta(hours=4),
            ),
            # מתחיל בתוך הטווח ומסתיים אחרי (ACTIVE)
            _make_reservation(
                self.v_overlap_end["id"],
                "ACTIVE",
                self.req_end - timedelta(hours=3),
                self.req_end + timedelta(hours=6),
            ),
            # השכרה קיימת שמכילה את כל הטווח המבוקש (CONFIRMED)
            _make_reservation(
                self.v_contained_by["id"],
                "CONFIRMED",
                self.req_start - timedelta(days=1),
                self.req_end + timedelta(days=1),
            ),
            # השכרה קיימת שמוכלת במלואה בתוך הטווח המבוקש (CONFIRMED)
            _make_reservation(
                self.v_contains["id"],
                "CONFIRMED",
                self.req_start + timedelta(hours=2),
                self.req_end - timedelta(hours=2),
            ),
        ]

        self.sb = FakeSearchSupabase(vehicles=self.vehicles, reservations=self.reservations)
        self.app = FastAPI()

        def fake_current_user():
            return {"id": 1, "email": "customer@example.com"}

        self.app.include_router(create_vehicles_router(self.sb, fake_current_user))
        self.client = TestClient(self.app)

    def _search_by_dt(self, start_str=None, end_str=None):
        params = {}
        if start_str is not None:
            params["start_datetime"] = start_str
        if end_str is not None:
            params["end_datetime"] = end_str
        with patch("services.vehicle_search_service.get_jerusalem_now", return_value=self.now):
            return self.client.get("/api/vehicles/search-by-datetime", params=params)

    def test_datetime_validation_errors_return_422(self):
        invalid_cases = [
            (None, self.req_end.isoformat()),
            ("", self.req_end.isoformat()),
            (self.req_start.isoformat(), None),
            (self.req_start.isoformat(), "   "),
            ("not-a-date", self.req_end.isoformat()),
            ("2027-01-10", self.req_end.isoformat()),  # תאריך בלבד ללא שעה
            ("2027-02-30T10:00:00", self.req_end.isoformat()),
            ((self.now - timedelta(minutes=1)).isoformat(), self.req_end.isoformat()),  # בעבר
            (self.req_start.isoformat(), self.req_start.isoformat()),  # סיום == התחלה
            (self.req_end.isoformat(), self.req_start.isoformat()),  # סיום < התחלה
        ]
        for start_val, end_val in invalid_cases:
            with self.subTest(start_val=start_val, end_val=end_val):
                resp = self._search_by_dt(start_val, end_val)
                self.assertEqual(resp.status_code, 422)

    def test_availability_and_overlap_filtering(self):
        resp = self._search_by_dt(self.req_start.isoformat(), self.req_end.isoformat())
        self.assertEqual(resp.status_code, 200)
        returned_ids = {item["id"] for item in resp.json()}

        expected_available_ids = {
            self.v_free_hybrid["id"],
            self.v_free_station["id"],
            self.v_pending_only["id"],
            self.v_cancelled_only["id"],
            self.v_back_to_back["id"],
        }
        self.assertEqual(returned_ids, expected_available_ids)

        # בדיקה מפורשת שכל הרכבים החסומים/לא-כשירים הוחרגו
        for excluded in (
            self.v_overlap_start,
            self.v_overlap_end,
            self.v_contained_by,
            self.v_contains,
            self.v_preparing,
            self.v_rented,
            self.v_maintenance,
            self.v_inactive,
            self.v_free_floating,
        ):
            self.assertNotIn(excluded["id"], returned_ids)

    def test_timezone_aware_utc_vs_jerusalem_overlap_not_lexicographical(self):
        # 2027-01-10T10:00:00Z היא 12:00 שעון ישראל (חורף UTC+2), ו-2027-01-12T10:00:00Z היא 12:00 שעון ישראל
        # השכרה קיימת מ-11:00 עד 13:00 שעון ישראל חופפת, למרות שמחרוזת Z שונה ממחרוזת +02:00
        v_tz = _make_vehicle("Volvo", "XC40", 2025, "available", "hybrid")
        sb_tz = FakeSearchSupabase(
            vehicles=[v_tz],
            reservations=[
                _make_reservation(
                    v_tz["id"],
                    "CONFIRMED",
                    datetime(2027, 1, 10, 11, 0, tzinfo=JERUSALEM_TZ),
                    datetime(2027, 1, 10, 13, 0, tzinfo=JERUSALEM_TZ),
                )
            ],
        )
        res = search_available_vehicles_by_datetime(
            sb_tz,
            start_datetime="2027-01-10T10:00:00Z",
            end_datetime="2027-01-12T10:00:00Z",
            now=self.now,
        )
        self.assertEqual(res, [])

    def test_requires_authentication(self):
        unauth_app = FastAPI()

        def reject_unauth():
            raise HTTPException(status_code=401, detail="נדרשת התחברות")

        unauth_app.include_router(create_vehicles_router(self.sb, reject_unauth))
        unauth_client = TestClient(unauth_app)
        resp = unauth_client.get(
            "/api/vehicles/search-by-datetime",
            params={
                "start_datetime": self.req_start.isoformat(),
                "end_datetime": self.req_end.isoformat(),
            },
        )
        self.assertEqual(resp.status_code, 401)

    def test_manufacturer_search_compatibility_and_shared_response_shape(self):
        resp_mfr = self.client.get("/api/vehicles/search", params={"manufacturer": "Toyota"})
        resp_dt = self._search_by_dt(self.req_start.isoformat(), self.req_end.isoformat())

        self.assertEqual(resp_mfr.status_code, 200)
        self.assertEqual(resp_dt.status_code, 200)
        # החיפוש לפי יצרן ממשיך לעבוד כרגיל
        self.assertEqual(len(resp_mfr.json()), 2)
        # שני ה-endpoints מחזירים בדיוק את אותם מפתחות (VehicleResponse)
        self.assertEqual(set(resp_mfr.json()[0].keys()), set(resp_dt.json()[0].keys()))

    def test_validate_search_datetime_range_direct(self):
        s, e = validate_search_datetime_range(
            "2027-01-10T12:00",
            "2027-01-10T14:30",
            now=self.now,
        )
        self.assertEqual(s.tzinfo, JERUSALEM_TZ)
        self.assertGreater(e, s)

        with self.assertRaises(InvalidDateTimeRangeError):
            validate_search_datetime_range("2027-01-10T08:59", "2027-01-10T12:00", now=self.now)

    def test_free_floating_excluded_while_station_based_and_hybrid_included(self):
        v_ff = _make_vehicle("Smart", "EQ", 2025, "available", "free_floating")
        v_sb = _make_vehicle("Mazda", "CX-5", 2025, "available", "station_based")
        v_hy = _make_vehicle("Toyota", "Prius", 2025, "available", "hybrid")

        sb_isolated = FakeSearchSupabase(vehicles=[v_ff, v_sb, v_hy], reservations=[])
        isolated_app = FastAPI()
        isolated_app.include_router(
            create_vehicles_router(sb_isolated, lambda: {"id": 1, "email": "customer@example.com"})
        )
        isolated_client = TestClient(isolated_app)

        with patch("services.vehicle_search_service.get_jerusalem_now", return_value=self.now):
            resp = isolated_client.get(
                "/api/vehicles/search-by-datetime",
                params={
                    "start_datetime": self.req_start.isoformat(),
                    "end_datetime": self.req_end.isoformat(),
                },
            )

        self.assertEqual(resp.status_code, 200)
        returned_ids = {item["id"] for item in resp.json()}
        self.assertEqual(returned_ids, {v_sb["id"], v_hy["id"]})
        self.assertNotIn(v_ff["id"], returned_ids)


if __name__ == "__main__":
    unittest.main()
