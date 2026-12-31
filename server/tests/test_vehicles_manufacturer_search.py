from datetime import datetime, timezone
import re
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
import uuid

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from services.vehicle_search_service import (  # noqa: E402
    InvalidManufacturerQueryError,
    aggregate_manufacturers,
    escape_like,
    list_vehicle_manufacturers,
    search_vehicles_by_manufacturer,
    validate_manufacturer_query,
)

try:
    from fastapi import FastAPI  # noqa: E402
    from fastapi.testclient import TestClient  # noqa: E402
    from routes.vehicles import create_vehicles_router  # noqa: E402

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False


def _ilike_pattern_to_regex(pattern: str) -> re.Pattern:
    """ממיר דפוס LIKE/ILIKE של PostgreSQL (עם escape בתו \\) לביטוי רגולרי לבדיקת מדמה הזיכרון."""
    parts = ["^"]
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\" and i + 1 < len(pattern):
            parts.append(re.escape(pattern[i + 1]))
            i += 2
        elif ch == "%":
            parts.append(".*")
            i += 1
        elif ch == "_":
            parts.append(".")
            i += 1
        else:
            parts.append(re.escape(ch))
            i += 1
    parts.append("$")
    return re.compile("".join(parts), re.IGNORECASE | re.DOTALL)


class FakeVehiclesTable:
    def __init__(self, rows):
        self._rows = rows
        self._in_filters = []
        self._ilike_filter = None
        self._orders = []

    def select(self, _columns: str):
        return self

    def in_(self, column: str, values):
        self._in_filters.append((column, set(values)))
        return self

    def ilike(self, column: str, pattern: str):
        self._ilike_filter = (column, _ilike_pattern_to_regex(pattern))
        return self

    def order(self, column: str, desc: bool = False):
        self._orders.append((column, desc))
        return self

    def execute(self):
        rows = [dict(r) for r in self._rows]
        for col, allowed in self._in_filters:
            rows = [r for r in rows if r.get(col) in allowed]
        if self._ilike_filter:
            col, regex = self._ilike_filter
            rows = [
                r for r in rows if isinstance(r.get(col), str) and regex.match(r[col])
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


class FakeVehiclesSupabase:
    def __init__(self, vehicles=None):
        self.vehicles = list(vehicles or [])

    def table(self, name: str):
        assert name == "vehicles"
        return FakeVehiclesTable(self.vehicles)


def _sample_vehicles():
    now = datetime.now(timezone.utc).isoformat()
    cat_id = str(uuid.uuid4())
    templates = [
        ("1000001", "Toyota", "Corolla Hybrid", 2025, "hybrid", "hybrid", "available"),
        ("1000002", "toyota", "Yaris Cross", 2024, "hybrid", "station_based", "preparing"),
        ("1000003", " Toyota ", "RAV4", 2025, "plug_in_hybrid", "hybrid", "available"),
        ("1000004", "Tesla", "Model 3", 2025, "electric", "free_floating", "available"),
        ("1000005", "Tesla", "Model Y", 2024, "electric", "station_based", "rented"),
        ("1000006", "Mitsubishi", "Outlander PHEV", 2024, "plug_in_hybrid", "hybrid", "available"),
        ("1000007", "Mitsubishi", "Space Star", 2023, "gasoline", "station_based", "maintenance"),
        ("1000008", "Smart", "Fortwo EQ", 2024, "electric", "free_floating", "available"),
    ]
    return [
        {
            "id": str(uuid.uuid4()),
            "license_plate": plate,
            "make": make,
            "model": model,
            "year": year,
            "category_id": cat_id,
            "propulsion_type": prop,
            "rental_model": rental,
            "status": status,
            "created_at": now,
            "updated_at": now,
        }
        for plate, make, model, year, prop, rental, status in templates
    ]


class TestVehicleManufacturerSearchService(unittest.TestCase):
    def setUp(self):
        self.sb = FakeVehiclesSupabase(_sample_vehicles())

    def test_list_manufacturers_deduplicated_counted_and_excludes_free_floating(self):
        manufacturers = list_vehicle_manufacturers(self.sb)
        self.assertEqual(
            manufacturers,
            [
                {"manufacturer": "Mitsubishi", "vehicle_count": 2},
                {"manufacturer": "Tesla", "vehicle_count": 1},
                {"manufacturer": "Toyota", "vehicle_count": 3},
            ],
        )
        # יצרן שכל רכביו הם free_floating (Smart) אינו מוצג כלל ברשימת היצרנים
        self.assertFalse(any(item["manufacturer"] == "Smart" for item in manufacturers))

    def test_list_manufacturers_when_empty(self):
        empty_sb = FakeVehiclesSupabase([])
        self.assertEqual(list_vehicle_manufacturers(empty_sb), [])

    def test_aggregate_ignores_blank_or_non_string_makes(self):
        rows = [{"make": "  "}, {"make": None}, {"make": "Kia"}, {"make": "kia"}]
        self.assertEqual(
            aggregate_manufacturers(rows),
            [{"manufacturer": "Kia", "vehicle_count": 2}],
        )

    def test_search_by_full_manufacturer_case_insensitive_excludes_free_floating(self):
        results = search_vehicles_by_manufacturer(self.sb, "tesla")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["make"], "Tesla")
        self.assertEqual(results[0]["model"], "Model Y")
        self.assertEqual(results[0]["rental_model"], "station_based")

        toyota_results = search_vehicles_by_manufacturer(self.sb, "  TOYOTA ")
        self.assertEqual(len(toyota_results), 3)
        self.assertEqual(
            {v["rental_model"] for v in toyota_results},
            {"hybrid", "station_based"},
        )

        # יצרן עם רכבי free_floating בלבד אינו מוחזר בחיפוש לפי יצרן
        self.assertEqual(search_vehicles_by_manufacturer(self.sb, "Smart"), [])

    def test_search_by_partial_manufacturer_name_excludes_free_floating(self):
        results = search_vehicles_by_manufacturer(self.sb, "tes")
        self.assertEqual(len(results), 1)
        self.assertEqual([v["model"] for v in results], ["Model Y"])
        self.assertTrue(all(v["rental_model"] != "free_floating" for v in results))

        mitsu_results = search_vehicles_by_manufacturer(self.sb, "subi")
        self.assertEqual(len(mitsu_results), 2)
        self.assertTrue(all(v["make"] == "Mitsubishi" for v in mitsu_results))
        self.assertEqual(
            {v["rental_model"] for v in mitsu_results},
            {"hybrid", "station_based"},
        )

    def test_search_with_no_matching_results_returns_empty_list(self):
        self.assertEqual(search_vehicles_by_manufacturer(self.sb, "Hyundai"), [])

    def test_wildcard_characters_are_escaped_literally(self):
        self.assertEqual(escape_like("100%_\\"), "100\\%\\_\\\\")
        self.assertEqual(search_vehicles_by_manufacturer(self.sb, "%"), [])
        self.assertEqual(search_vehicles_by_manufacturer(self.sb, "____"), [])

    def test_invalid_or_missing_manufacturer_query_raises_error(self):
        for bad in (None, "", "   ", "a" * 101, "Te\x00sla", "Te\nsla"):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidManufacturerQueryError):
                    validate_manufacturer_query(bad)
                with self.assertRaises(InvalidManufacturerQueryError):
                    search_vehicles_by_manufacturer(self.sb, bad)


@unittest.skipUnless(HAS_FASTAPI, "FastAPI/TestClient are installed inside the Docker container")
class TestVehicleManufacturerApiEndpoints(unittest.TestCase):
    def setUp(self):
        self.sb = FakeVehiclesSupabase(_sample_vehicles())
        self.app = FastAPI()

        def fake_get_current_user():
            return {"id": 1, "email": "customer@example.com"}

        self.app.include_router(create_vehicles_router(self.sb, fake_get_current_user))
        self.client = TestClient(self.app)

    def test_get_manufacturers_endpoint(self):
        resp = self.client.get("/api/vehicles/manufacturers")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.json(),
            [
                {"manufacturer": "Mitsubishi", "vehicle_count": 2},
                {"manufacturer": "Tesla", "vehicle_count": 1},
                {"manufacturer": "Toyota", "vehicle_count": 3},
            ],
        )

    def test_search_endpoint_full_partial_and_empty_results(self):
        resp_full = self.client.get("/api/vehicles/search", params={"manufacturer": "Toyota"})
        self.assertEqual(resp_full.status_code, 200)
        self.assertEqual(len(resp_full.json()), 3)
        self.assertEqual(
            {item["rental_model"] for item in resp_full.json()},
            {"hybrid", "station_based"},
        )

        resp_partial = self.client.get("/api/vehicles/search", params={"manufacturer": "tes"})
        self.assertEqual(resp_partial.status_code, 200)
        self.assertEqual(len(resp_partial.json()), 1)
        self.assertEqual(resp_partial.json()[0]["model"], "Model Y")
        self.assertEqual(resp_partial.json()[0]["rental_model"], "station_based")

        resp_free_floating_only = self.client.get(
            "/api/vehicles/search", params={"manufacturer": "Smart"}
        )
        self.assertEqual(resp_free_floating_only.status_code, 200)
        self.assertEqual(resp_free_floating_only.json(), [])

        resp_none = self.client.get("/api/vehicles/search", params={"manufacturer": "Mazda"})
        self.assertEqual(resp_none.status_code, 200)
        self.assertEqual(resp_none.json(), [])

    def test_search_endpoint_invalid_inputs_return_422(self):
        for params in (
            {},
            {"manufacturer": ""},
            {"manufacturer": "   "},
            {"manufacturer": "x" * 101},
        ):
            with self.subTest(params=params):
                resp = self.client.get("/api/vehicles/search", params=params)
                self.assertEqual(resp.status_code, 422)

    def test_auth_required_on_manufacturer_endpoints(self):
        from fastapi import HTTPException

        auth_app = FastAPI()

        def reject_unauth():
            raise HTTPException(status_code=401, detail="נדרשת התחברות")

        auth_app.include_router(create_vehicles_router(self.sb, reject_unauth))
        auth_client = TestClient(auth_app)

        self.assertEqual(auth_client.get("/api/vehicles/manufacturers").status_code, 401)
        self.assertEqual(
            auth_client.get("/api/vehicles/search", params={"manufacturer": "Tesla"}).status_code,
            401,
        )


if __name__ == "__main__":
    unittest.main()
