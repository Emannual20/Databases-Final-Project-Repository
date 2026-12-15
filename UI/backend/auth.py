"""
UI/backend/auth.py  |  Administrator authentication for MachineX (Python standard library only)

Public visitors use MachineX without an account (read-only). One or more
administrators may sign in to use the operations that change shared records.

Storage: a SEPARATE SQLite file (default: <project db name>-auth.db next to it;
on a server, in its private data directory). It is never opened by the
analytics code, never listed by /api/db/overview and never served.

  admin_user     username, scrypt hash (no plaintext anywhere), active flag
  session        SHA-256 of the session token only, CSRF token, idle/absolute expiry, revoked flag
  login_attempt  keyed hash of the client address (not the address), username, success, time
  audit_log      timestamp, actor, action, entity, id, result (never passwords, tokens or cookies)
  meta           a random per-installation key for the client-address hash

Passwords: hashlib.scrypt (OpenSSL), N = 2**17, r = 8, p = 1 (128 MiB, the
OWASP minimum for scrypt), 16-byte random salt, 64-byte key, constant-time
comparison. Hashing is serialised so several logins cannot exhaust memory.

Sessions: 32 random bytes (secrets.token_urlsafe) in the cookie
'machinex_session' (HttpOnly, Secure, SameSite=Strict, Path=<prefix>/, host
only). The server stores only its SHA-256, so a copy of auth.db cannot be
replayed. Idle timeout 60 min, absolute lifetime 8 h. A fresh token is issued
at every login and any token presented with the login is revoked (no session
fixation). Changing a password revokes every session of that user.

CSRF: every authenticated write needs the session's CSRF token in the
X-CSRF-Token header (synchronizer token), on top of SameSite=Strict and the
Origin check in app.py.

Throttling: 5 failed logins per client in 15 min, or 20 per username in
15 min, block further attempts for 15 min (HTTP 429). nginx adds its own
per-address limit on the login URL.

Roles (group feedback, local proposal): admin_user.role is 'admin' (default,
every existing account) or 'technician'. A technician account carries
admin_user.technician_id, the stable primary key of the technician row in
the application database (never a display name). The two databases are
separate files, so there is no foreign key between them: app.py checks on
every login and every request that the technician exists and is active.
The two columns are added by _migrate() (idempotent, ALTER TABLE ADD COLUMN);
reverting is ALTER TABLE admin_user DROP COLUMN for both after removing the
technician accounts. One account per technician (partial unique index).
"""
import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

AUTH_DB: Path | None = None           # set by app.main(); tests derive it from app.DB_PATH
COOKIE = "machinex_session"
IDLE_SECONDS = 60 * 60
ABSOLUTE_SECONDS = 8 * 60 * 60
SCRYPT = {"n": 2 ** 17, "r": 8, "p": 1, "dklen": 64}
SCRYPT_MAXMEM = 256 * 1024 * 1024
WINDOW = 15 * 60
MAX_FAIL_CLIENT = 5
MAX_FAIL_USER = 20
MIN_PASSWORD = 12
_hash_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_user (
    username      TEXT PRIMARY KEY CHECK (length(username) BETWEEN 3 AND 64 AND username NOT GLOB '*[^A-Za-z0-9._-]*'),
    password_hash TEXT NOT NULL CHECK (password_hash LIKE 'scrypt$%'),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_ts    TEXT NOT NULL,
    updated_ts    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS session (
    token_hash   TEXT PRIMARY KEY CHECK (length(token_hash) = 64),
    username     TEXT NOT NULL REFERENCES admin_user (username) ON DELETE CASCADE,
    csrf_token   TEXT NOT NULL,
    created_ts   REAL NOT NULL,
    last_seen_ts REAL NOT NULL,
    expires_ts   REAL NOT NULL,
    revoked      INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0, 1))
);
CREATE TABLE IF NOT EXISTS login_attempt (
    attempt_id  INTEGER PRIMARY KEY,
    ts          REAL NOT NULL,
    client_hash TEXT NOT NULL,
    username    TEXT NOT NULL,
    success     INTEGER NOT NULL CHECK (success IN (0, 1))
);
CREATE INDEX IF NOT EXISTS ix_login_attempt_ts ON login_attempt (ts);
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id  INTEGER PRIMARY KEY,
    ts        TEXT NOT NULL,
    actor     TEXT NOT NULL,
    action    TEXT NOT NULL,
    entity    TEXT,
    entity_id TEXT,
    result    TEXT NOT NULL,
    detail    TEXT
);
"""


class AuthError(Exception):
    """401: not signed in, or bad credentials (message is always generic)."""


class Throttled(Exception):
    """429: too many failed logins."""
    def __init__(self, retry_after: int):
        super().__init__("Too many failed sign-in attempts. Try again later.")
        self.retry_after = retry_after


def db_path() -> Path:
    if AUTH_DB is not None:
        return AUTH_DB
    import app                                    # tests set app.DB_PATH only
    return Path(app.DB_PATH).with_name(Path(app.DB_PATH).stem + "-auth.db")


ROLES = ("admin", "technician")
_migrate_lock = threading.Lock()

ROLE_DDL = [
    "ALTER TABLE admin_user ADD COLUMN role TEXT NOT NULL DEFAULT 'admin' CHECK (role IN ('admin', 'technician'))",
    "ALTER TABLE admin_user ADD COLUMN technician_id INTEGER CHECK (technician_id IS NULL OR technician_id > 0)",
]
ROLE_GUARDS = """
CREATE UNIQUE INDEX IF NOT EXISTS ux_admin_user_one_account_per_technician
    ON admin_user (technician_id) WHERE technician_id IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS trg_admin_user_role_insert BEFORE INSERT ON admin_user
    WHEN (NEW.role = 'technician') <> (NEW.technician_id IS NOT NULL)
    BEGIN SELECT RAISE(ABORT, 'a technician account needs technician_id; an administrator account has none'); END;
CREATE TRIGGER IF NOT EXISTS trg_admin_user_role_update BEFORE UPDATE OF role, technician_id ON admin_user
    WHEN (NEW.role = 'technician') <> (NEW.technician_id IS NOT NULL)
    BEGIN SELECT RAISE(ABORT, 'a technician account needs technician_id; an administrator account has none'); END;
"""


def _migrate(conn):
    """Add the role columns to an auth database created before roles existed (idempotent, checked on every
    connection: a cheap PRAGMA, and correct even when a file is replaced at the same path)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(admin_user)")}
    if "role" not in cols or "technician_id" not in cols:
        with _migrate_lock:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(admin_user)")}
            with conn:
                for ddl, col in zip(ROLE_DDL, ("role", "technician_id")):
                    if col not in cols:
                        conn.execute(ddl)
    conn.executescript(ROLE_GUARDS)


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------

def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    with _hash_lock:
        key = hashlib.scrypt(password.encode("utf-8"), salt=salt, maxmem=SCRYPT_MAXMEM, **SCRYPT)
    return f"scrypt${SCRYPT['n'].bit_length() - 1}${SCRYPT['r']}${SCRYPT['p']}${_b64(salt)}${_b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, log_n, r, p, salt, key = stored.split("$")
        if algo != "scrypt":
            return False
        salt_b, key_b = base64.b64decode(salt), base64.b64decode(key)
        with _hash_lock:
            got = hashlib.scrypt(password.encode("utf-8"), salt=salt_b, n=2 ** int(log_n), r=int(r), p=int(p),
                                 dklen=len(key_b), maxmem=SCRYPT_MAXMEM)
        return hmac.compare_digest(got, key_b)
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = None


def _dummy_hash() -> str:
    """A real hash to verify against for unknown users, so timing does not reveal valid names."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
    return _DUMMY_HASH


def check_password_policy(password: str):
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"the password must have at least {MIN_PASSWORD} characters")
    if len(password) > 1024:
        raise ValueError("the password is too long")


def set_password(username: str, password: str) -> None:
    """Create the administrator or replace the password; revokes every session of that user."""
    check_password_policy(password)
    h = hash_password(password)
    conn = connect()
    try:
        with conn:
            conn.execute("""INSERT INTO admin_user (username, password_hash, created_ts, updated_ts) VALUES (?, ?, ?, ?)
                            ON CONFLICT (username) DO UPDATE SET password_hash = excluded.password_hash,
                                                                 is_active = 1, updated_ts = excluded.updated_ts""",
                         (username, h, now_iso(), now_iso()))
            conn.execute("UPDATE session SET revoked = 1 WHERE username = ?", (username,))
            audit(conn, "cli", "password_set", "admin_user", username, "ok")
    finally:
        conn.close()


def set_technician_account(username: str, password: str, technician_id: int) -> None:
    """Create or reset a technician's account, bound to technician.technician_id of the application database.
    The caller (admin_cli, tests) checks that the technician exists; app.py checks it again on every request.
    An existing administrator account is never turned into a technician account."""
    check_password_policy(password)
    if not isinstance(technician_id, int) or isinstance(technician_id, bool) or technician_id <= 0:
        raise ValueError("technician_id must be a positive whole number")
    h = hash_password(password)
    conn = connect()
    try:
        with conn:
            row = conn.execute("SELECT role FROM admin_user WHERE username = ?", (username,)).fetchone()
            if row is not None and row["role"] != "technician":
                raise ValueError(f"{username} is an administrator account; choose another name for the technician")
            conn.execute("""INSERT INTO admin_user (username, password_hash, role, technician_id, created_ts, updated_ts)
                            VALUES (?, ?, 'technician', ?, ?, ?)
                            ON CONFLICT (username) DO UPDATE SET password_hash = excluded.password_hash,
                                technician_id = excluded.technician_id, is_active = 1, updated_ts = excluded.updated_ts""",
                         (username, h, technician_id, now_iso(), now_iso()))
            conn.execute("UPDATE session SET revoked = 1 WHERE username = ?", (username,))
            audit(conn, "cli", "technician_account_set", "admin_user", username, "ok", f"technician_id={technician_id}")
    finally:
        conn.close()


def delete_user(username: str) -> bool:
    conn = connect()
    try:
        with conn:
            n = conn.execute("DELETE FROM admin_user WHERE username = ?", (username,)).rowcount
            audit(conn, "cli", "admin_deleted", "admin_user", username, "ok" if n else "not_found")
        return bool(n)
    finally:
        conn.close()


def revoke_all() -> int:
    conn = connect()
    try:
        with conn:
            n = conn.execute("UPDATE session SET revoked = 1 WHERE revoked = 0").rowcount
            audit(conn, "cli", "sessions_revoked", "session", None, "ok", f"{n} sessions")
        return n
    finally:
        conn.close()


def list_users() -> list:
    conn = connect()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT username, role, technician_id, is_active, created_ts, updated_ts FROM admin_user ORDER BY username")]
    finally:
        conn.close()


# ---------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------

def audit(conn, actor, action, entity=None, entity_id=None, result="ok", detail=None):
    conn.execute("INSERT INTO audit_log (ts, actor, action, entity, entity_id, result, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (now_iso(), actor, action, entity, None if entity_id is None else str(entity_id), result,
                  None if detail is None else str(detail)[:300]))


def record(actor, action, entity=None, entity_id=None, result="ok", detail=None):
    conn = connect()
    try:
        with conn:
            audit(conn, actor, action, entity, entity_id, result, detail)
    finally:
        conn.close()


def recent_audit(limit: int = 100) -> list:
    conn = connect()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM audit_log ORDER BY audit_id DESC LIMIT ?", (limit,))]
    finally:
        conn.close()


# ---------------------------------------------------------------------
# Login, sessions
# ---------------------------------------------------------------------

def _client_hash(conn, client: str) -> str:
    row = conn.execute("SELECT value FROM meta WHERE key = 'client_key'").fetchone()
    if row is None:
        key = secrets.token_hex(32)
        conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('client_key', ?)", (key,))
        row = conn.execute("SELECT value FROM meta WHERE key = 'client_key'").fetchone()
    return hmac.new(bytes.fromhex(row["value"]), client.encode(), hashlib.sha256).hexdigest()[:32]


def _username_key(conn, username: str) -> str:
    """What login_attempt keeps instead of the typed name: a keyed hash (same secret as the client hash). The
    per-user throttle still works, but a password typed into the username field is never stored."""
    return "u:" + _client_hash(conn, "user:" + username)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _throttle(conn, client_h: str, user_key: str):
    t = time.time()
    conn.execute("DELETE FROM login_attempt WHERE ts < ?", (t - 86400,))
    # Rows written before usernames were hashed hold the typed text: remove them (they only fed the throttle).
    conn.execute("DELETE FROM login_attempt WHERE username NOT LIKE 'u:%'")
    for col, val, limit in (("client_hash", client_h, MAX_FAIL_CLIENT), ("username", user_key, MAX_FAIL_USER)):
        rows = conn.execute(f"SELECT ts FROM login_attempt WHERE {col} = ? AND success = 0 AND ts > ? ORDER BY ts",
                            (val, t - WINDOW)).fetchall()
        if len(rows) >= limit:
            raise Throttled(int(rows[-limit]["ts"] + WINDOW - t) + 1)


def login(username: str, password: str, client: str, old_token: str | None = None) -> dict:
    """Verify, then issue a NEW session. Raises AuthError (generic) or Throttled."""
    username = (username or "").strip()
    password = password or ""
    if not (0 < len(username) <= 64) or not (0 < len(password) <= 1024):
        raise AuthError("Invalid username or password.")
    conn = connect()
    try:
        with conn:
            ch = _client_hash(conn, client)
            uk = _username_key(conn, username)
            _throttle(conn, ch, uk)
        row = conn.execute("SELECT password_hash, role, technician_id FROM admin_user WHERE username = ? AND is_active = 1",
                           (username,)).fetchone()
        ok = verify_password(password, row["password_hash"] if row else _dummy_hash()) and row is not None
        with conn:
            conn.execute("INSERT INTO login_attempt (ts, client_hash, username, success) VALUES (?, ?, ?, ?)",
                         (time.time(), ch, uk, int(ok)))
            if not ok:
                audit(conn, username if row else "(unknown user)", "login", "session", None, "denied")
        if not ok:                                   # raised after the commit, so the failure is counted
            raise AuthError("Invalid username or password.")
        with conn:
            if old_token:
                conn.execute("UPDATE session SET revoked = 1 WHERE token_hash = ?", (_token_hash(old_token),))
            token, csrf, t = secrets.token_urlsafe(32), secrets.token_urlsafe(32), time.time()
            conn.execute("""INSERT INTO session (token_hash, username, csrf_token, created_ts, last_seen_ts, expires_ts)
                            VALUES (?, ?, ?, ?, ?, ?)""", (_token_hash(token), username, csrf, t, t, t + ABSOLUTE_SECONDS))
            conn.execute("DELETE FROM session WHERE expires_ts < ? OR (revoked = 1 AND last_seen_ts < ?)", (t, t - 86400))
            audit(conn, username, "login", "session", None, "ok")
        return {"token": token, "username": username, "csrf_token": csrf, "expires_ts": t + ABSOLUTE_SECONDS,
                "role": row["role"], "technician_id": row["technician_id"]}
    finally:
        conn.close()


def session_for(token: str | None) -> dict | None:
    """The live session for a cookie value, refreshing its idle timer; None if absent/expired/revoked."""
    if not token or len(token) > 200:
        return None
    conn = connect()
    try:
        row = conn.execute("""SELECT s.token_hash, s.username, s.csrf_token, s.last_seen_ts, s.expires_ts, s.revoked,
                                     u.role, u.technician_id
                              FROM session s JOIN admin_user u ON u.username = s.username AND u.is_active = 1
                              WHERE s.token_hash = ?""", (_token_hash(token),)).fetchone()
        t = time.time()
        if row is None or row["revoked"] or t > row["expires_ts"] or t - row["last_seen_ts"] > IDLE_SECONDS:
            return None
        with conn:
            conn.execute("UPDATE session SET last_seen_ts = ? WHERE token_hash = ?", (t, row["token_hash"]))
        return {"username": row["username"], "csrf_token": row["csrf_token"],
                "expires_ts": min(row["expires_ts"], t + IDLE_SECONDS),
                "role": row["role"], "technician_id": row["technician_id"]}
    finally:
        conn.close()


def logout(token: str | None) -> str | None:
    if not token:
        return None
    conn = connect()
    try:
        with conn:
            row = conn.execute("SELECT username FROM session WHERE token_hash = ? AND revoked = 0", (_token_hash(token),)).fetchone()
            conn.execute("UPDATE session SET revoked = 1 WHERE token_hash = ?", (_token_hash(token),))
            if row:
                audit(conn, row["username"], "logout", "session", None, "ok")
        return row["username"] if row else None
    finally:
        conn.close()


def csrf_ok(session: dict, header_value: str | None) -> bool:
    return bool(header_value) and hmac.compare_digest(session["csrf_token"], header_value)


def cookie_header(token: str, path: str, secure: bool, max_age: int = ABSOLUTE_SECONDS) -> str:
    parts = [f"{COOKIE}={token}", f"Path={path}", f"Max-Age={max_age}", "HttpOnly", "SameSite=Strict"]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def clear_cookie_header(path: str, secure: bool) -> str:
    return cookie_header("", path, secure, max_age=0)
