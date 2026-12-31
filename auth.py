"""Accounts and "remember me".

Storage: Supabase if its secrets are set, otherwise a local SQLite file.
Passwords are stored only as salted scrypt hashes. "Remember me" keeps a random token in the
browser's localStorage; the database holds only a hash of that token.
"""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from pathlib import Path

import requests
import streamlit as st

REMEMBER_DAYS = 90
DB_FILE = Path(__file__).with_name("startpage.db")
DEFAULT_PREFS = {"watchlist": ["AAPL", "MSFT"], "favorites": [], "feeds": ["Top stories", "NPR"]}


# ---------- storage ----------
class SQLiteStore:
    persistent_on_cloud = False

    def __init__(self, path=DB_FILE):
        self.path = path
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, salt TEXT,"
                       " password_hash TEXT, zip TEXT, prefs TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,"
                       " username TEXT, expires_at INTEGER)")

    def _db(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)  # autocommit
        db.row_factory = sqlite3.Row
        return _Closing(db)

    def get_user(self, username):
        with self._db() as db:
            row = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return {**dict(row), "prefs": json.loads(row["prefs"])} if row else None

    def add_user(self, user):
        with self._db() as db:
            db.execute("INSERT INTO users VALUES(?,?,?,?,?)",
                       (user["username"], user["salt"], user["password_hash"], user["zip"],
                        json.dumps(user["prefs"])))

    def update_user(self, username, zip_code, prefs):
        with self._db() as db:
            db.execute("UPDATE users SET zip=?, prefs=? WHERE username=?",
                       (zip_code, json.dumps(prefs), username))

    def add_session(self, token_hash, username, expires_at):
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (token_hash, username, expires_at))

    def get_session(self, token_hash):
        with self._db() as db:
            row = db.execute("SELECT * FROM sessions WHERE token_hash=?", (token_hash,)).fetchone()
        return dict(row) if row else None

    def delete_session(self, token_hash):
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))


class _Closing:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *exc):
        self.db.close()


class SupabaseStore:
    persistent_on_cloud = True

    def __init__(self, url, key):
        self.base = url.rstrip("/") + "/rest/v1/"
        self.headers = {"apikey": key, "Authorization": f"Bearer {key}"}

    def _call(self, method, table, params=None, body=None):
        r = requests.request(method, self.base + table, params=params, json=body,
                             headers=self.headers, timeout=12)
        r.raise_for_status()
        return r.json() if method == "GET" else None

    def get_user(self, username):
        rows = self._call("GET", "users", {"username": f"eq.{username}"})
        return rows[0] if rows else None

    def add_user(self, user):
        self._call("POST", "users", body=user)

    def update_user(self, username, zip_code, prefs):
        self._call("PATCH", "users", {"username": f"eq.{username}"},
                   {"zip": zip_code, "prefs": prefs})

    def add_session(self, token_hash, username, expires_at):
        self._call("DELETE", "sessions", {"expires_at": f"lt.{int(time.time())}"})
        self._call("POST", "sessions", body={"token_hash": token_hash, "username": username,
                                             "expires_at": expires_at})

    def get_session(self, token_hash):
        rows = self._call("GET", "sessions", {"token_hash": f"eq.{token_hash}"})
        return rows[0] if rows else None

    def delete_session(self, token_hash):
        self._call("DELETE", "sessions", {"token_hash": f"eq.{token_hash}"})


@st.cache_resource
def get_store():
    try:
        return SupabaseStore(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])
    except (KeyError, FileNotFoundError):
        return SQLiteStore()


# ---------- accounts ----------
def _hash_password(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_account(store, username, password, zip_code):
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9._@+-]{3,60}", username):
        raise ValueError("Use 3-60 letters, numbers or . _ @ + - for your username or email.")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    if store.get_user(username):
        raise ValueError("That username is taken.")
    salt = secrets.token_hex(16)
    store.add_user({"username": username, "salt": salt,
                    "password_hash": _hash_password(password, salt),
                    "zip": zip_code, "prefs": DEFAULT_PREFS})
    return username


@st.cache_resource
def _failures():
    return {}


def check_password(store, username, password):
    username = username.strip().lower()
    count, last = _failures().get(username, (0, 0))
    if count >= 5 and time.time() - last < 300:
        raise ValueError("Too many tries. Wait 5 minutes and try again.")
    user = store.get_user(username)
    if user and hmac.compare_digest(user["password_hash"], _hash_password(password, user["salt"])):
        _failures().pop(username, None)
        return username
    _failures()[username] = (count + 1, time.time())
    raise ValueError("Wrong username or password.")


def issue_token(store, username):
    token = secrets.token_urlsafe(32)
    store.add_session(_hash_token(token), username, int(time.time()) + REMEMBER_DAYS * 86400)
    return token


def user_for_token(store, token):
    row = store.get_session(_hash_token(token))
    if row and row["expires_at"] > time.time():
        return row["username"]
    return None


def revoke_token(store, token):
    store.delete_session(_hash_token(token))


# ---------- browser side of "remember me" ----------
_JS = """
export default function ({ data, setStateValue, parentElement }) {
  const KEY = "startpage_token";
  let value = "";
  try {
    if (data.write === "") localStorage.removeItem(KEY);
    else if (data.write) localStorage.setItem(KEY, data.write);
    value = localStorage.getItem(KEY) || "";
  } catch (e) {}
  if (parentElement.lastSent !== value) {
    parentElement.lastSent = value;
    setStateValue("token", value);
  }
}
"""
_storage = st.components.v2.component("startpage_token_store", js=_JS)


def browser_token(write=None):
    """write=None reads, "" forgets, a string saves. Returns None until the browser has answered."""
    result = _storage(key="token_store", data={"write": write}, on_token_change=lambda: None)
    return result.token
