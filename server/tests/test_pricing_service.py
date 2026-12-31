from datetime import datetime, timedelta, timezone
from decimal import Decimal
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from zoneinfo import ZoneInfo
import uuid

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from services.pricing_service import (  # noqa: E402
    CURRENCY,
    VAT_RATE,
    InvalidPricingRangeError,
    breakdown_to_json_dict,
    calculate_price_breakdown,
)

try:
    from fastapi import FastAPI, HTTPException  # noqa: E402
    from fastapi.testclient import TestClient  # noqa: E402
    from routes.reservations import create_reservations_router  # noqa: E402

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

JERUSALEM_TZ = ZoneInfo("Asia/Jerusalem")


class FakeTableQuery:
    def __init__(self, rows):
        self._rows = rows
        self._filters = []
        self._limit = None
        self._update_data = None

    def select(self, _columns: str):
        return self

    def eq(self, column: str, value):
        self._filters.append((column, value))
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def update(self, data):
        self._update_data = dict(data)
        return self

    def _matches(self, row: dict) -> bool:
        return all(row.get(col) == val for col, val in self._filters)

    def execute(self):
        if self._update_data is not None:
            updated = []
            for row in self._rows:
                if self._matches(row):
                    row.update(self._update_data)
                    updated.append(dict(row))
            return SimpleNamespace(data=updated)

        matched = [dict(row) for row in self._rows if self._matches(row)]
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=matched)


class FakeSupabase:
    def __init__(self, vehicles=None, categories=None, reservations=None):
        self.tables = {
            "vehicles": list(vehicles or []),
            "vehicle_categories": list(categories or []),
            "reservations": list(reservations or []),
        }

    def table(self, name: str):
        assert name in self.tables, f"Unexpected table: {name}"
        return FakeTableQuery(self.tables[name])


class TestPricingServiceUnit(unittest.TestCase):
    def setUp(self):
        self.rates = {
            "rate_per_minute": "1.50",
            "rate_per_hour": "45.00",
            "max_daily_rate": "220.00",
            "rate_per_km": "0.85",
        }
        self.start = datetime(2027, 3, 1, 10, 0, tzinfo=JERUSALEM_TZ)

    def test_line_items_sum_equals_total_amount_with_decimal_precision(self):
        end = self.start + timedelta(hours=2, minutes=37)
        tricky_rates = {
            "rate_per_minute": "0.33",
            "rate_per_hour": "19.99",
            "max_daily_rate": "250.00",
            "rate_per_km": "0.77",
        }
        result = calculate_price_breakdown(
            rates=tricky_rates,
            start_datetime=self.start,
            end_datetime=end,
            driver_profile_adjustment=Decimal("-5.15"),
            special_time_adjustment=Decimal("12.40"),
            extras=[{"code": "child_seat", "label": "כיסא בטיחות", "amount": "25.00"}],
        )

        self.assertEqual(result["currency"], CURRENCY)
        self.assertEqual(result["vat_rate"], VAT_RATE)
        self.assertEqual(result["duration"], {"total_minutes": 157, "days": 0, "hours": 2, "minutes": 37})

        items_sum = sum((item["amount"] for item in result["line_items"]), Decimal("0.00"))
        self.assertEqual(items_sum, result["total_amount"])
        self.assertEqual(result["subtotal_before_vat"] + result["vat_amount"], result["total_amount"])
        self.assertTrue(all(isinstance(item["amount"], Decimal) for item in result["line_items"]))

        json_safe = breakdown_to_json_dict(result)
        self.assertEqual(json_safe["total_amount"], str(result["total_amount"]))

    def test_max_daily_rate_cap_applied_for_partial_and_multi_day(self):
        # 6 hours * 45 = 270 > 220 -> capped to 220.00 before VAT
        result_partial = calculate_price_breakdown(
            rates=self.rates,
            start_datetime=self.start,
            end_datetime=self.start + timedelta(hours=6),
        )
        self.assertEqual(result_partial["subtotal_before_vat"], Decimal("220.00"))
        self.assertEqual(result_partial["vat_amount"], Decimal("39.60"))
        self.assertEqual(result_partial["total_amount"], Decimal("259.60"))
        self.assertTrue(
            any(item["code"] == "daily_cap_adjustment" and item["amount"] == Decimal("-50.00")
                for item in result_partial["line_items"])
        )

        # 1 full day (220) + 10 hours (450 -> capped to 220) = 440 before VAT
        result_multi = calculate_price_breakdown(
            rates=self.rates,
            start_datetime=self.start,
            end_datetime=self.start + timedelta(days=1, hours=10),
        )
        self.assertEqual(result_multi["subtotal_before_vat"], Decimal("440.00"))
        items_sum = sum((item["amount"] for item in result_multi["line_items"]), Decimal("0.00"))
        self.assertEqual(items_sum, result_multi["total_amount"])

    def test_under_daily_cap_has_no_cap_adjustment(self):
        result = calculate_price_breakdown(
            rates=self.rates,
            start_datetime=self.start,
            end_datetime=self.start + timedelta(hours=2, minutes=10),
        )
        # 2 * 45 + 10 * 1.50 = 105.00
        self.assertEqual(result["subtotal_before_vat"], Decimal("105.00"))
        self.assertFalse(any(item["code"] == "daily_cap_adjustment" for item in result["line_items"]))
        self.assertEqual(result["vat_amount"], Decimal("18.90"))
        self.assertEqual(result["total_amount"], Decimal("123.90"))

    def test_rejects_invalid_date_ranges(self):
        for bad_end in (self.start, self.start - timedelta(minutes=1)):
            with self.subTest(bad_end=bad_end):
                with self.assertRaises(InvalidPricingRangeError):
                    calculate_price_breakdown(
                        rates=self.rates,
                        start_datetime=self.start,
                        end_datetime=bad_end,
                    )

    def test_timezone_normalization_utc_vs_jerusalem(self):
        # 2027-03-01T08:00:00Z == 2027-03-01T10:00:00+02:00 (2 hours)
        start_utc = datetime(2027, 3, 1, 8, 0, tzinfo=timezone.utc)
        end_jlm = datetime(2027, 3, 1, 12, 0, tzinfo=JERUSALEM_TZ)
        result = calculate_price_breakdown(self.rates, start_utc, end_jlm)
        self.assertEqual(result["duration"]["total_minutes"], 120)
        self.assertEqual(result["subtotal_before_vat"], Decimal("90.00"))


@unittest.skipUnless(HAS_FASTAPI, "FastAPI/TestClient are installed inside the Docker container")
class TestPricingAndTermsEndpoints(unittest.TestCase):
    def setUp(self):
        self.user_id = 10
        self.other_user_id = 20
        self.current_user = {"id": self.user_id, "email": "owner@example.com"}

        self.category_id = str(uuid.uuid4())
        self.vehicle_id = str(uuid.uuid4())
        self.reservation_id = str(uuid.uuid4())

        self.start = datetime(2027, 3, 5, 10, 0, tzinfo=JERUSALEM_TZ)
        self.end = datetime(2027, 3, 5, 16, 0, tzinfo=JERUSALEM_TZ)  # 6 hours -> capped at 220

        self.sb = FakeSupabase(
            categories=[
                {
                    "id": self.category_id,
                    "name": "Compact",
                    "rate_per_minute": "1.50",
                    "rate_per_hour": "45.00",
                    "max_daily_rate": "220.00",
                    "rate_per_km": "0.85",
                }
            ],
            vehicles=[{"id": self.vehicle_id, "category_id": self.category_id}],
            reservations=[
                {
                    "id": self.reservation_id,
                    "user_id": self.user_id,
                    "vehicle_id": self.vehicle_id,
                    "pickup_branch_id": str(uuid.uuid4()),
                    "return_branch_id": str(uuid.uuid4()),
                    "start_datetime": self.start.isoformat(),
                    "end_datetime": self.end.isoformat(),
                    "status": "PENDING_COMPLETION",
                    "pricing_breakdown": None,
                    "estimated_total": None,
                    "terms_accepted": False,
                    "terms_accepted_at": None,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            ],
        )

        self.app = FastAPI()
        self.app.include_router(
            create_reservations_router(self.sb, lambda: self.current_user)
        )
        self.client = TestClient(self.app)

    def test_price_breakdown_endpoint_success_and_validation(self):
        resp = self.client.post(
            "/api/reservations/price-breakdown",
            json={
                "vehicle_id": self.vehicle_id,
                "start_datetime": self.start.isoformat(),
                "end_datetime": self.end.isoformat(),
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["currency"], "ILS")
        self.assertEqual(Decimal(str(data["subtotal_before_vat"])), Decimal("220.00"))
        self.assertEqual(Decimal(str(data["vat_amount"])), Decimal("39.60"))
        self.assertEqual(Decimal(str(data["total_amount"])), Decimal("259.60"))
        items_sum = sum((Decimal(str(item["amount"])) for item in data["line_items"]), Decimal("0.00"))
        self.assertEqual(items_sum, Decimal(str(data["total_amount"])))

        # טווח זמנים לא תקין -> 400
        bad_resp = self.client.post(
            "/api/reservations/price-breakdown",
            json={
                "vehicle_id": self.vehicle_id,
                "start_datetime": self.end.isoformat(),
                "end_datetime": self.start.isoformat(),
            },
        )
        self.assertEqual(bad_resp.status_code, 400)

        # רכב לא קיים -> 404
        missing_resp = self.client.post(
            "/api/reservations/price-breakdown",
            json={
                "vehicle_id": str(uuid.uuid4()),
                "start_datetime": self.start.isoformat(),
                "end_datetime": self.end.isoformat(),
            },
        )
        self.assertEqual(missing_resp.status_code, 404)

    def test_confirm_terms_rejects_false_with_400_and_does_not_update(self):
        resp = self.client.post(
            f"/api/reservations/{self.reservation_id}/confirm-terms",
            json={"terms_accepted": False},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("לאשר", resp.json()["detail"])
        stored = self.sb.tables["reservations"][0]
        self.assertFalse(stored["terms_accepted"])
        self.assertIsNone(stored["terms_accepted_at"])

    def test_confirm_terms_accepts_true_persists_breakdown_and_checks_ownership(self):
        # משתמש אחר -> 403
        self.current_user = {"id": self.other_user_id, "email": "other@example.com"}
        forbidden_resp = self.client.post(
            f"/api/reservations/{self.reservation_id}/confirm-terms",
            json={"terms_accepted": True},
        )
        self.assertEqual(forbidden_resp.status_code, 403)

        # בעלים -> 200 ושמירת pricing_breakdown + estimated_total + terms_accepted_at
        self.current_user = {"id": self.user_id, "email": "owner@example.com"}
        ok_resp = self.client.post(
            f"/api/reservations/{self.reservation_id}/confirm-terms",
            json={"terms_accepted": True},
        )
        self.assertEqual(ok_resp.status_code, 200)
        res = ok_resp.json()["reservation"]
        self.assertTrue(res["terms_accepted"])
        self.assertIsNotNone(res["terms_accepted_at"])
        self.assertEqual(Decimal(str(res["estimated_total"])), Decimal("259.60"))
        self.assertIsNotNone(res["pricing_breakdown"])
        self.assertEqual(res["pricing_breakdown"]["total_amount"], "259.60")

    def test_confirm_terms_requires_auth_and_valid_id(self):
        unauth_app = FastAPI()

        def reject_unauth():
            raise HTTPException(status_code=401, detail="נדרשת התחברות")

        unauth_app.include_router(create_reservations_router(self.sb, reject_unauth))
        unauth_client = TestClient(unauth_app)
        self.assertEqual(
            unauth_client.post(
                f"/api/reservations/{self.reservation_id}/confirm-terms",
                json={"terms_accepted": True},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/reservations/not-a-uuid/confirm-terms",
                json={"terms_accepted": True},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                f"/api/reservations/{uuid.uuid4()}/confirm-terms",
                json={"terms_accepted": True},
            ).status_code,
            404,
        )


if __name__ == "__main__":
    unittest.main()
