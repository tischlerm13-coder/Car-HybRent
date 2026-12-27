import os
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import bcrypt
from fastapi.testclient import TestClient

SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

import main  # noqa: E402


class FakeUsersTableQuery:
    def __init__(self, users: list):
        self._users = users
        self._op = None
        self._ilike_filter = None
        self._eq_filter = None
        self._insert_row = None

    def select(self, _columns: str):
        self._op = "select"
        return self

    def ilike(self, column: str, pattern: str):
        self._ilike_filter = (column, pattern.lower())
        return self

    def eq(self, column: str, value):
        self._eq_filter = (column, value)
        return self

    def insert(self, payload: dict):
        self._op = "insert"
        self._insert_row = dict(payload)
        return self

    def execute(self):
        if self._op == "select":
            rows = self._users
            if self._ilike_filter:
                col, target = self._ilike_filter
                rows = [
                    row
                    for row in rows
                    if isinstance(row.get(col), str) and row[col].lower() == target
                ]
            if self._eq_filter:
                col, target = self._eq_filter
                rows = [row for row in rows if row.get(col) == target]
            return SimpleNamespace(data=[dict(row) for row in rows])

        if self._op == "insert":
            next_id = max((u["id"] for u in self._users), default=0) + 1
            created = {"id": next_id, **self._insert_row}
            self._users.append(created)
            return SimpleNamespace(data=[dict(created)])

        raise AssertionError(f"Unsupported op: {self._op}")


class FakeAuthSupabaseClient:
    def __init__(self, initial_users=None):
        self.users = list(initial_users or [])

    def table(self, name: str):
        assert name == "users"
        return FakeUsersTableQuery(self.users)


class AuthEndpointsTests(unittest.TestCase):
    def setUp(self):
        main.login_rate_limiter._hits.clear()
        main.register_rate_limiter._hits.clear()

        legacy_hash = bcrypt.hashpw(b"LegacyPass123", bcrypt.gensalt()).decode("utf-8")
        self.fake_supabase = FakeAuthSupabaseClient(
            initial_users=[
                {
                    "id": 1,
                    "username": None,  # משתמש ישן ללא username
                    "email": "legacy@example.com",
                    "password_hash": legacy_hash,
                }
            ]
        )
        self.client = TestClient(main.app)

    def test_register_and_login_with_username_and_email(self):
        with patch.object(main, "supabase", self.fake_supabase), patch.dict(
            os.environ, {"AUTH_SECRET": "test-auth-secret-key-for-unit-tests"}
        ):
            # הרשמה תקינה עם שם משתמש ומייל
            reg_res = self.client.post(
                "/api/register",
                json={
                    "username": "Yossi_Cohen",
                    "email": "Yossi@Example.com",
                    "password": "StrongPassword123",
                    "confirm_password": "StrongPassword123",
                },
            )
            self.assertEqual(reg_res.status_code, 201)
            self.assertEqual(reg_res.json()["user"]["username"], "Yossi_Cohen")
            self.assertEqual(reg_res.json()["user"]["email"], "yossi@example.com")

            # התחברות באמצעות שם משתמש (case-insensitive)
            login_user_res = self.client.post(
                "/api/login",
                json={
                    "identifier": "yossi_cohen",
                    "password": "StrongPassword123",
                },
            )
            self.assertEqual(login_user_res.status_code, 200)
            body_u = login_user_res.json()
            self.assertEqual(body_u["email"], "yossi@example.com")
            self.assertEqual(body_u["username"], "Yossi_Cohen")
            self.assertTrue(body_u["access_token"])

            # התחברות באמצעות אימייל ב-identifier (case-insensitive)
            login_email_res = self.client.post(
                "/api/login",
                json={
                    "identifier": "YOSSI@example.com",
                    "password": "StrongPassword123",
                },
            )
            self.assertEqual(login_email_res.status_code, 200)
            self.assertEqual(login_email_res.json()["username"], "Yossi_Cohen")

            # תאימות לאחור: קריאת API ישנה עם שדה email בלבד
            login_legacy_field = self.client.post(
                "/api/login",
                json={
                    "email": "yossi@example.com",
                    "password": "StrongPassword123",
                },
            )
            self.assertEqual(login_legacy_field.status_code, 200)
            self.assertEqual(login_legacy_field.json()["email"], "yossi@example.com")

    def test_legacy_user_without_username_can_still_login_by_email(self):
        with patch.object(main, "supabase", self.fake_supabase), patch.dict(
            os.environ, {"AUTH_SECRET": "test-auth-secret-key-for-unit-tests"}
        ):
            res = self.client.post(
                "/api/login",
                json={
                    "identifier": "legacy@example.com",
                    "password": "LegacyPass123",
                },
            )
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertEqual(body["email"], "legacy@example.com")
            self.assertIsNone(body["username"])
            self.assertIn("legacy@example.com", body["message"])

    def test_register_rejects_duplicates_and_invalid_fields(self):
        with patch.object(main, "supabase", self.fake_supabase):
            # ולידציה: שדות לא תקינים
            bad_res = self.client.post(
                "/api/register",
                json={
                    "username": "ab",
                    "email": "not-an-email",
                    "password": "short",
                    "confirm_password": "other",
                },
            )
            self.assertEqual(bad_res.status_code, 422)
            fields = bad_res.json()["field_errors"]
            self.assertIn("username", fields)
            self.assertIn("email", fields)
            self.assertIn("password", fields)
            self.assertIn("confirm_password", fields)

            # מייל קיים (משתמש ישן)
            dup_email = self.client.post(
                "/api/register",
                json={
                    "username": "new_user_1",
                    "email": "LEGACY@example.com",
                    "password": "StrongPassword123",
                    "confirm_password": "StrongPassword123",
                },
            )
            self.assertEqual(dup_email.status_code, 409)
            self.assertIn("email", dup_email.json()["field_errors"])

    def test_login_rejects_bad_credentials_and_empty_input(self):
        with patch.object(main, "supabase", self.fake_supabase), patch.dict(
            os.environ, {"AUTH_SECRET": "test-auth-secret-key-for-unit-tests"}
        ):
            empty_res = self.client.post("/api/login", json={"identifier": "", "password": ""})
            self.assertEqual(empty_res.status_code, 400)

            wrong_user = self.client.post(
                "/api/login", json={"identifier": "ghost_user", "password": "SomePassword123"}
            )
            self.assertEqual(wrong_user.status_code, 401)

            wrong_pass = self.client.post(
                "/api/login", json={"identifier": "legacy@example.com", "password": "WrongPassword"}
            )
            self.assertEqual(wrong_pass.status_code, 401)


if __name__ == "__main__":
    unittest.main()
