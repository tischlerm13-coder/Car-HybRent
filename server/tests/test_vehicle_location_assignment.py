from datetime import datetime, timezone
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
import uuid

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

try:
    from fastapi import FastAPI, HTTPException  # noqa: E402
    from fastapi.testclient import TestClient  # noqa: E402
    from routes.activity_zones import create_activity_zones_router  # noqa: E402
    from routes.vehicles import create_vehicles_router  # noqa: E402

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


class FakeTableQuery:
    def __init__(self, rows):
        self._rows = rows
        self._filters = []
        self._orders = []
        self._insert_data = None
        self._update_data = None

    def select(self, _columns: str):
        return self

    def eq(self, column: str, value):
        self._filters.append((column, value))
        return self

    def order(self, column: str, desc: bool = False):
        self._orders.append((column, desc))
        return self

    def insert(self, data):
        self._insert_data = dict(data)
        return self

    def update(self, data):
        self._update_data = dict(data)
        return self

    def _matches(self, row: dict) -> bool:
        return all(row.get(col) == val for col, val in self._filters)

    def execute(self):
        now = datetime.now(timezone.utc).isoformat()
        if self._insert_data is not None:
            row = {
                "id": str(uuid.uuid4()),
                "created_at": now,
                "updated_at": now,
                **self._insert_data,
            }
            self._rows.append(row)
            return SimpleNamespace(data=[dict(row)])

        if self._update_data is not None:
            updated_rows = []
            for row in self._rows:
                if self._matches(row):
                    row.update(self._update_data)
                    row["updated_at"] = now
                    updated_rows.append(dict(row))
            return SimpleNamespace(data=updated_rows)

        matched = [dict(row) for row in self._rows if self._matches(row)]
        for col, desc in reversed(self._orders):
            matched.sort(key=lambda r: str(r.get(col) or ""), reverse=desc)
        return SimpleNamespace(data=matched)


class FakeSupabase:
    def __init__(self, vehicles=None, branches=None, activity_zones=None, categories=None):
        self.tables = {
            "vehicles": list(vehicles or []),
            "branches": list(branches or []),
            "activity_zones": list(activity_zones or []),
            "vehicle_categories": list(categories or []),
        }

    def table(self, name: str):
        assert name in self.tables, f"Unexpected table: {name}"
        return FakeTableQuery(self.tables[name])


@unittest.skipUnless(HAS_FASTAPI, "FastAPI/TestClient are installed inside the Docker container")
class TestActivityZonesAndVehicleAssignment(unittest.TestCase):
    def setUp(self):
        now = datetime.now(timezone.utc).isoformat()
        self.category_id = str(uuid.uuid4())
        self.branch_tlv = str(uuid.uuid4())
        self.branch_haifa = str(uuid.uuid4())
        self.branch_inactive = str(uuid.uuid4())
        self.zone_tlv = str(uuid.uuid4())
        self.zone_haifa = str(uuid.uuid4())
        self.zone_inactive = str(uuid.uuid4())

        self.vehicle_station = str(uuid.uuid4())
        self.vehicle_free_floating = str(uuid.uuid4())
        self.vehicle_hybrid = str(uuid.uuid4())
        self.vehicle_rented = str(uuid.uuid4())
        self.vehicle_maintenance = str(uuid.uuid4())
        self.vehicle_inactive = str(uuid.uuid4())

        def make_vehicle(vid, plate, rental_model, status, home_branch_id=None, activity_zone_id=None):
            return {
                "id": vid,
                "license_plate": plate,
                "make": "Toyota",
                "model": "Corolla Hybrid",
                "year": 2025,
                "category_id": self.category_id,
                "propulsion_type": "hybrid",
                "rental_model": rental_model,
                "status": status,
                "home_branch_id": home_branch_id,
                "activity_zone_id": activity_zone_id,
                "created_at": now,
                "updated_at": now,
            }

        self.sb = FakeSupabase(
            categories=[{"id": self.category_id, "name": "Compact"}],
            branches=[
                {"id": self.branch_tlv, "name": "סניף תל אביב", "address": "תל אביב", "is_active": True},
                {"id": self.branch_haifa, "name": "סניף חיפה", "address": "חיפה", "is_active": True},
                {"id": self.branch_inactive, "name": "סניף לא פעיל", "address": "באר שבע", "is_active": False},
            ],
            activity_zones=[
                {"id": self.zone_tlv, "name": "אזור תל אביב", "city": "תל אביב", "description": "הדגמה", "is_active": True},
                {"id": self.zone_haifa, "name": "אזור חיפה", "city": "חיפה", "description": "הדגמה", "is_active": True},
                {"id": self.zone_inactive, "name": "אזור לא פעיל", "city": "באר שבע", "description": "הדגמה", "is_active": False},
            ],
            vehicles=[
                make_vehicle(self.vehicle_station, "1111111", "station_based", "preparing"),
                make_vehicle(self.vehicle_free_floating, "2222222", "free_floating", "available"),
                make_vehicle(self.vehicle_hybrid, "3333333", "hybrid", "available"),
                make_vehicle(self.vehicle_rented, "4444444", "station_based", "rented", home_branch_id=self.branch_tlv),
                make_vehicle(self.vehicle_maintenance, "5555555", "free_floating", "maintenance", activity_zone_id=self.zone_tlv),
                make_vehicle(self.vehicle_inactive, "6666666", "hybrid", "inactive"),
            ],
        )

        self.app = FastAPI()

        def fake_user():
            return {"id": 1, "email": "admin@example.com"}

        self.app.include_router(create_activity_zones_router(self.sb, fake_user))
        self.app.include_router(create_vehicles_router(self.sb, fake_user))
        self.client = TestClient(self.app)

    def test_get_active_activity_zones_only_and_sorted(self):
        resp = self.client.get("/api/activity-zones")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data), 2)
        self.assertEqual([z["id"] for z in data], [self.zone_haifa, self.zone_tlv])
        self.assertNotIn(self.zone_inactive, {z["id"] for z in data})
        self.assertTrue(all(set(z.keys()) == {"id", "name", "city", "description"} for z in data))

    def test_unauthenticated_requests_rejected_401(self):
        unauth_app = FastAPI()

        def reject_unauth():
            raise HTTPException(status_code=401, detail="נדרשת התחברות")

        unauth_app.include_router(create_activity_zones_router(self.sb, reject_unauth))
        unauth_app.include_router(create_vehicles_router(self.sb, reject_unauth))
        unauth_client = TestClient(unauth_app)

        self.assertEqual(unauth_client.get("/api/activity-zones").status_code, 401)
        self.assertEqual(
            unauth_client.patch(
                f"/api/vehicles/{self.vehicle_station}/assignment",
                json={"home_branch_id": self.branch_tlv, "activity_zone_id": None},
            ).status_code,
            401,
        )

    def test_station_based_assignment_rules(self):
        # תקין: תחנת אם פעילה בלבד
        resp = self.client.patch(
            f"/api/vehicles/{self.vehicle_station}/assignment",
            json={"home_branch_id": self.branch_tlv, "activity_zone_id": None},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["home_branch_id"], self.branch_tlv)
        self.assertIsNone(body["activity_zone_id"])

        # שינוי שיוך לסניף פעיל אחר
        resp_reassign = self.client.patch(
            f"/api/vehicles/{self.vehicle_station}/assignment",
            json={"home_branch_id": self.branch_haifa, "activity_zone_id": None},
        )
        self.assertEqual(resp_reassign.status_code, 200)
        self.assertEqual(resp_reassign.json()["home_branch_id"], self.branch_haifa)

        # דחיית אזור פעילות שאינו null
        resp_zone = self.client.patch(
            f"/api/vehicles/{self.vehicle_station}/assignment",
            json={"home_branch_id": self.branch_tlv, "activity_zone_id": self.zone_tlv},
        )
        self.assertEqual(resp_zone.status_code, 422)

        # חובה תחנת אם
        resp_missing_branch = self.client.patch(
            f"/api/vehicles/{self.vehicle_station}/assignment",
            json={"home_branch_id": None, "activity_zone_id": None},
        )
        self.assertEqual(resp_missing_branch.status_code, 422)

        # סניף לא פעיל / לא קיים
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_station}/assignment",
                json={"home_branch_id": self.branch_inactive, "activity_zone_id": None},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_station}/assignment",
                json={"home_branch_id": str(uuid.uuid4()), "activity_zone_id": None},
            ).status_code,
            404,
        )

    def test_free_floating_assignment_rules(self):
        # תקין: אזור פעילות פעיל בלבד
        resp = self.client.patch(
            f"/api/vehicles/{self.vehicle_free_floating}/assignment",
            json={"home_branch_id": None, "activity_zone_id": self.zone_tlv},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIsNone(body["home_branch_id"])
        self.assertEqual(body["activity_zone_id"], self.zone_tlv)

        # דחיית תחנת אם שאינה null
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_free_floating}/assignment",
                json={"home_branch_id": self.branch_tlv, "activity_zone_id": self.zone_tlv},
            ).status_code,
            422,
        )

        # חובה אזור פעילות
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_free_floating}/assignment",
                json={"home_branch_id": None, "activity_zone_id": None},
            ).status_code,
            422,
        )

        # אזור לא פעיל / לא קיים
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_free_floating}/assignment",
                json={"home_branch_id": None, "activity_zone_id": self.zone_inactive},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_free_floating}/assignment",
                json={"home_branch_id": None, "activity_zone_id": str(uuid.uuid4())},
            ).status_code,
            404,
        )

    def test_hybrid_assignment_rules(self):
        # תקין: שניהם פעילים
        resp = self.client.patch(
            f"/api/vehicles/{self.vehicle_hybrid}/assignment",
            json={"home_branch_id": self.branch_tlv, "activity_zone_id": self.zone_tlv},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["home_branch_id"], self.branch_tlv)
        self.assertEqual(body["activity_zone_id"], self.zone_tlv)

        # חסר סניף או חסר אזור
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_hybrid}/assignment",
                json={"home_branch_id": self.branch_tlv, "activity_zone_id": None},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_hybrid}/assignment",
                json={"home_branch_id": None, "activity_zone_id": self.zone_tlv},
            ).status_code,
            422,
        )

        # אחד מהם לא פעיל
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_hybrid}/assignment",
                json={"home_branch_id": self.branch_inactive, "activity_zone_id": self.zone_tlv},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{self.vehicle_hybrid}/assignment",
                json={"home_branch_id": self.branch_tlv, "activity_zone_id": self.zone_inactive},
            ).status_code,
            400,
        )

    def test_unavailable_statuses_rejected_409_and_missing_vehicle_404(self):
        for vid in (self.vehicle_rented, self.vehicle_maintenance, self.vehicle_inactive):
            with self.subTest(vehicle_id=vid):
                resp = self.client.patch(
                    f"/api/vehicles/{vid}/assignment",
                    json={"home_branch_id": self.branch_haifa, "activity_zone_id": None},
                )
                self.assertEqual(resp.status_code, 409)

        self.assertEqual(
            self.client.patch(
                f"/api/vehicles/{uuid.uuid4()}/assignment",
                json={"home_branch_id": self.branch_tlv, "activity_zone_id": None},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.patch(
                "/api/vehicles/not-a-uuid/assignment",
                json={"home_branch_id": self.branch_tlv, "activity_zone_id": None},
            ).status_code,
            400,
        )

    def test_extra_fields_rejected_422(self):
        resp = self.client.patch(
            f"/api/vehicles/{self.vehicle_station}/assignment",
            json={"home_branch_id": self.branch_tlv, "status": "available"},
        )
        self.assertEqual(resp.status_code, 422)

    def test_create_vehicle_optional_assignment_backwards_compatible(self):
        # קריאה קיימת ללא שדות שיוך עדיין עובדת
        resp_basic = self.client.post(
            "/api/vehicles",
            json={
                "license_plate": "77-777-77",
                "make": "Hyundai",
                "model": "Ioniq 5",
                "year": 2025,
                "category_id": self.category_id,
                "propulsion_type": "electric",
                "rental_model": "free_floating",
            },
        )
        self.assertEqual(resp_basic.status_code, 201)
        self.assertIsNone(resp_basic.json()["home_branch_id"])
        self.assertIsNone(resp_basic.json()["activity_zone_id"])

        # קריאה עם שיוך תקין בעת היצירה
        resp_with_assignment = self.client.post(
            "/api/vehicles",
            json={
                "license_plate": "88-888-88",
                "make": "Kia",
                "model": "Niro",
                "year": 2025,
                "category_id": self.category_id,
                "propulsion_type": "hybrid",
                "rental_model": "hybrid",
                "home_branch_id": self.branch_tlv,
                "activity_zone_id": self.zone_tlv,
            },
        )
        self.assertEqual(resp_with_assignment.status_code, 201)
        self.assertEqual(resp_with_assignment.json()["home_branch_id"], self.branch_tlv)
        self.assertEqual(resp_with_assignment.json()["activity_zone_id"], self.zone_tlv)


if __name__ == "__main__":
    unittest.main()
