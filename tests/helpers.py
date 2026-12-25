"""Reusable helpers, constants, and typed client wrappers for Farmly tests."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

DEFAULT_PASSWORD = "NYC_Password123!"

DEMO_ACCOUNTS = {
    "admin": {"email": "admin@farmly.gr", "password": DEFAULT_PASSWORD, "home": "/admin"},
    "member": {"email": "donald@farmly.gr", "password": DEFAULT_PASSWORD, "home": "/browse"},
    "scrooge": {"email": "scrooge@farmly.gr", "password": DEFAULT_PASSWORD, "home": "/producer/dashboard"},
    "daisy": {"email": "daisy@farmly.gr", "password": DEFAULT_PASSWORD, "home": "/producer/dashboard"},
    "grandma": {"email": "grandma@farmly.gr", "password": DEFAULT_PASSWORD, "home": "/producer/dashboard"},
    "transporter": {"email": "launchpad@farmly.gr", "password": DEFAULT_PASSWORD, "home": "/transporter"},
}

ROLE_HOME = {
    "member": "/browse",
    "producer": "/producer/dashboard",
    "transporter": "/transporter",
    "admin": "/admin",
}

CSRF_META_RE = re.compile(r'<meta\s+name="csrf-token"\s+content="([^"]+)"')


def extract_csrf_token(html: str) -> str:
    """Extract the CSRF token rendered in base.html's meta tag."""
    match = CSRF_META_RE.search(html)
    if not match:
        raise AssertionError("No CSRF meta tag found in rendered HTML.")
    return match.group(1)


def open_db(db_path: str) -> sqlite3.Connection:
    """Open a direct SQLite connection to inspect or manipulate test DB state."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


class FarmlyClient:
    """Convenience wrapper around Flask's test client with role/CSRF helpers."""

    def __init__(self, client, use_csrf: bool = False):
        self.raw = client
        self.use_csrf = use_csrf
        self._csrf_token: str | None = None

    def refresh_csrf(self) -> str:
        """Fetch a page and cache the active session's CSRF token."""
        resp = self.raw.get("/")
        assert resp.status_code == 200
        self._csrf_token = extract_csrf_token(resp.get_data(as_text=True))
        return self._csrf_token

    @property
    def csrf_token(self) -> str:
        if not self._csrf_token:
            return self.refresh_csrf()
        return self._csrf_token

    def _headers(self, headers: dict[str, str] | None = None, include_csrf: bool = True) -> dict[str, str]:
        merged = dict(headers or {})
        if self.use_csrf and include_csrf:
            merged.setdefault("X-CSRF-Token", self.csrf_token)
        return merged

    def get(self, url: str, **kwargs):
        return self.raw.get(url, **kwargs)

    def post(self, url: str, json: Any = None, headers: dict[str, str] | None = None, include_csrf: bool = True, **kwargs):
        return self.raw.post(url, json=json, headers=self._headers(headers, include_csrf=include_csrf), **kwargs)

    def put(self, url: str, json: Any = None, headers: dict[str, str] | None = None, include_csrf: bool = True, **kwargs):
        return self.raw.put(url, json=json, headers=self._headers(headers, include_csrf=include_csrf), **kwargs)

    def delete(self, url: str, headers: dict[str, str] | None = None, include_csrf: bool = True, **kwargs):
        return self.raw.delete(url, headers=self._headers(headers, include_csrf=include_csrf), **kwargs)

    def login(self, email: str, password: str = DEFAULT_PASSWORD):
        resp = self.raw.post("/api/auth/login", json={"email": email, "password": password})
        if resp.status_code == 200 and self.use_csrf:
            self.refresh_csrf()
        return resp

    def login_as(self, account_key: str):
        acct = DEMO_ACCOUNTS[account_key]
        resp = self.login(acct["email"], acct["password"])
        assert resp.status_code == 200, f"Login failed for {account_key}: {resp.get_data(as_text=True)}"
        return resp

    def logout(self):
        resp = self.post("/api/auth/logout")
        self._csrf_token = None
        return resp

    def register(
        self,
        full_name: str,
        email: str,
        password: str = "ValidPass123!",
        role: str = "member",
        **extra,
    ):
        payload = {
            "full_name": full_name,
            "email": email,
            "password": password,
            "role": role,
            **extra,
        }
        resp = self.raw.post("/api/auth/register", json=payload)
        if resp.status_code == 201 and self.use_csrf:
            self.refresh_csrf()
        return resp

    def get_producer_by_name(self, farm_name: str) -> dict[str, Any]:
        resp = self.get("/api/producers")
        assert resp.status_code == 200
        producers = resp.get_json()["producers"]
        return next(p for p in producers if p["farm_name"] == farm_name)

    def get_user_by_email(self, email: str) -> dict[str, Any]:
        resp = self.get("/api/admin/users")
        assert resp.status_code == 200
        users = resp.get_json()["users"]
        return next(u for u in users if u["email"] == email)

    def place_order(
        self,
        producer_id: int,
        items: list[dict[str, int]],
        delivery_address: str = "1313 Webfoot Walk, Duckburg, Calisota",
    ):
        return self.post(
            "/api/orders",
            json={
                "producer_id": producer_id,
                "delivery_address": delivery_address,
                "items": items,
            },
        )


def assert_json_error(resp, status_code: int, message_substring: str | None = None) -> dict[str, Any]:
    """Assert an API error response has the expected status and JSON error field."""
    assert resp.status_code == status_code, (
        f"Expected {status_code}, got {resp.status_code}: {resp.get_data(as_text=True)}"
    )
    data = resp.get_json()
    assert isinstance(data, dict) and "error" in data, f"Missing 'error' key in {data!r}"
    if message_substring:
        assert message_substring.lower() in data["error"].lower(), (
            f"Expected {message_substring!r} in error {data['error']!r}"
        )
    return data


def assert_redirect_to(resp, expected_path: str) -> None:
    """Assert an HTTP redirect points to the expected path."""
    assert resp.status_code in (301, 302, 303, 307, 308), (
        f"Expected redirect to {expected_path}, got {resp.status_code}"
    )
    location = resp.headers.get("Location", "")
    assert location.endswith(expected_path), f"Expected redirect to {expected_path}, got {location!r}"
