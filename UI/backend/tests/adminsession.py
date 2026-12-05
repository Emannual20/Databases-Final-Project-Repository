"""Test helper: create a throw-away administrator in the test's auth database
(derived from app.DB_PATH, so always inside the test's temporary folder) and
sign in over HTTP like the browser does. The password is random per run and
never printed."""
import json
import secrets
import urllib.request

import auth

TEST_ADMIN = "test-admin"


def create_admin(username: str = TEST_ADMIN) -> str:
    password = secrets.token_urlsafe(18)
    auth.set_password(username, password)
    return password


def login(base: str, username: str, password: str, extra_headers: dict | None = None):
    """POST /api/auth/login; returns (status, body, cookie value or None, raw Set-Cookie)."""
    req = urllib.request.Request(base + "/api/auth/login", method="POST",
                                 data=json.dumps({"username": username, "password": password}).encode(),
                                 headers={"Content-Type": "application/json", "Origin": base, **(extra_headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.headers.get("Set-Cookie") or ""
            body = json.loads(r.read())
            status = r.status
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), None, e.headers.get("Set-Cookie") or ""
    token = raw.split(";", 1)[0].partition("=")[2] or None
    return status, body, token, raw


def admin_headers(base: str, username: str = TEST_ADMIN) -> dict:
    """Headers of a signed-in administrator's same-origin JSON POST."""
    status, body, token, _ = login(base, username, create_admin(username))
    assert status == 200 and token, (status, body)
    return {"Content-Type": "application/json", "Origin": base,
            "Cookie": f"{auth.COOKIE}={token}", "X-CSRF-Token": body["csrf_token"]}
