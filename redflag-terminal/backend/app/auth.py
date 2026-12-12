"""Accounts: sign-up, log-in, session tokens and per-user settings (watchlist, custom thresholds).

Storage:  DATABASE_URL=postgres://user:pass@host/db  → Postgres (pg8000, pure Python; e.g. Neon or Vercel Postgres).
          otherwise SQLite at RF_DB_PATH (default: the cache folder). On Vercel the SQLite file lives in /tmp and is
          wiped on every cold start, so set DATABASE_URL there.
Tokens:   HMAC-SHA256 signed (JWT format), 30-day expiry. Secret = AUTH_SECRET, else a random secret kept in the database.
Passwords: PBKDF2-SHA256, 240,000 iterations, 16-byte salt. Plain passwords are never stored or logged."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import ssl
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from .sec import CACHE_DIR

ITER = 240_000
TOKEN_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[a-z]{2,}$", re.I)
_lock = threading.Lock()
_fails = {}


class AuthError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


# ------------------------------------------------------------------------------------------------- storage ----
class DB:
    def __init__(self):
        url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
        self.pg = bool(url and url.startswith(("postgres://", "postgresql://")))
        self.url = url
        if not self.pg:
            self.path = Path(os.environ.get("RF_DB_PATH", CACHE_DIR / "redflag.db"))
        self._init()

    @property
    def kind(self):
        return "postgres" if self.pg else ("sqlite (ephemeral on Vercel — set DATABASE_URL)" if os.environ.get("VERCEL") else "sqlite")

    def _connect(self):
        if self.pg:
            import pg8000.dbapi  # noqa: PLC0415 — only needed when DATABASE_URL is set
            u = urlparse(self.url)
            ctx = None if "sslmode=disable" in (u.query or "") else ssl.create_default_context()
            return pg8000.dbapi.connect(user=unquote(u.username or ""), password=unquote(u.password or ""), host=u.hostname,
                                        port=u.port or 5432, database=(u.path or "/").lstrip("/") or "postgres", ssl_context=ctx, timeout=10)
        return sqlite3.connect(self.path, timeout=10)

    def q(self, sql, args=(), one=False, many=False):
        if self.pg:
            sql = sql.replace("?", "%s")
        with _lock:
            con = self._connect()
            try:
                cur = con.cursor()
                cur.execute(sql, tuple(args))
                rows = cur.fetchall() if (one or many) and cur.description else None
                con.commit()
            finally:
                con.close()
        if one:
            return rows[0] if rows else None
        return rows

    def _init(self):
        self.q("""CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL, pw TEXT NOT NULL,
            created REAL NOT NULL, last_login REAL, prefs TEXT NOT NULL DEFAULT '{}', welcome TEXT)""")
        self.q("CREATE TABLE IF NOT EXISTS app_settings (k TEXT PRIMARY KEY, v TEXT NOT NULL)")


_db = None


def db():
    global _db
    if _db is None:
        _db = DB()
    return _db


def _secret():
    env = os.environ.get("AUTH_SECRET")
    if env:
        return env.encode()
    row = db().q("SELECT v FROM app_settings WHERE k=?", ("auth_secret",), one=True)
    if row:
        return row[0].encode()
    s = secrets.token_hex(32)
    try:
        db().q("INSERT INTO app_settings (k, v) VALUES (?, ?)", ("auth_secret", s))
    except Exception:
        pass
    row = db().q("SELECT v FROM app_settings WHERE k=?", ("auth_secret",), one=True)
    return (row[0] if row else s).encode()


# ------------------------------------------------------------------------------------------- passwords/tokens ----
def hash_pw(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, ITER)
    return f"pbkdf2_sha256${ITER}${salt.hex()}${dk.hex()}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        _, it, salt, dk = stored.split("$")
        got = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(got.hex(), dk)
    except Exception:
        return False


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(uid: str) -> str:
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps({"sub": uid, "iat": int(time.time()), "exp": int(time.time()) + TOKEN_DAYS * 86400}).encode())
    sig = _b64(hmac.new(_secret(), f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


def read_token(tok: str):
    try:
        head, body, sig = tok.split(".")
        want = _b64(hmac.new(_secret(), f"{head}.{body}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(want, sig):
            return None
        data = json.loads(_unb64(body))
        return data["sub"] if data.get("exp", 0) > time.time() else None
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------- accounts ----
def _public(row):
    uid, email, name, created, last, prefs = row
    return {"id": uid, "email": email, "name": name, "created": created, "lastLogin": last, "prefs": json.loads(prefs or "{}")}


def signup(name: str, email: str, password: str):
    name, email = (name or "").strip(), (email or "").strip().lower()
    if len(name) < 2:
        raise AuthError(400, "Please enter your full name.")
    if not EMAIL_RE.match(email):
        raise AuthError(400, "Please enter a valid email address.")
    if len(password or "") < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise AuthError(400, "Password must be at least 8 characters and include a letter and a number.")
    if db().q("SELECT id FROM users WHERE email=?", (email,), one=True):
        raise AuthError(409, "An account with this email already exists. Log in instead.")
    uid = secrets.token_hex(12)
    now = time.time()
    db().q("INSERT INTO users (id, email, name, pw, created, last_login, prefs) VALUES (?,?,?,?,?,?,?)",
           (uid, email, name, hash_pw(password), now, now, "{}"))
    return uid, user(uid)


def login(email: str, password: str):
    email = (email or "").strip().lower()
    recent = [t for t in _fails.get(email, []) if t > time.time() - 900]
    if len(recent) >= 8:
        raise AuthError(429, "Too many attempts. Try again in 15 minutes.")
    row = db().q("SELECT id, pw FROM users WHERE email=?", (email,), one=True)
    if not row or not check_pw(password or "", row[1]):
        _fails[email] = recent + [time.time()]
        raise AuthError(401, "Incorrect email or password.")
    _fails.pop(email, None)
    db().q("UPDATE users SET last_login=? WHERE id=?", (time.time(), row[0]))
    return row[0], user(row[0])


def user(uid: str):
    row = db().q("SELECT id, email, name, created, last_login, prefs FROM users WHERE id=?", (uid,), one=True)
    return _public(row) if row else None


def from_header(authorization: str | None):
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    uid = read_token(authorization.split(" ", 1)[1].strip())
    return user(uid) if uid else None


def save_prefs(uid: str, prefs: dict):
    keep = {k: prefs[k] for k in ("watchlist", "thresholds", "reports", "tags") if k in prefs}
    raw = json.dumps(keep)
    if len(raw) > 200_000:
        raise AuthError(413, "Settings are too large to save.")
    db().q("UPDATE users SET prefs=? WHERE id=?", (raw, uid))
    return user(uid)


def set_welcome(uid: str, status: str):
    db().q("UPDATE users SET welcome=? WHERE id=?", (status, uid))
