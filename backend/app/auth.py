"""Најава: корисничко име и лозинка (scrypt), сесија во колаче. Само стандардна библиотека."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
import unicodedata

from . import config

COOKIE = "kn_session"
MAX_AGE = 30 * 86400
# shortcut: нема ограничување на обидите за најава; да се додаде ако серверот излезе надвор од локална мрежа


def _username(v):
    """Исто име без разлика на големи и мали букви; None ако не е дозволено."""
    v = unicodedata.normalize("NFKC", str(v or "")).strip().casefold()
    return v if re.fullmatch(r"[\w.@-]{3,40}", v) else None


def _hash(password, salt):
    raw = unicodedata.normalize("NFKC", password).encode("utf-8", "surrogatepass")
    return hashlib.scrypt(raw, salt=salt, n=2 ** 14, r=8, p=1).hex()


def _token_hash(token):
    return hashlib.sha256((token or "").encode("utf-8", "surrogatepass")).hexdigest()


def register(conn, username, email, password, into=None):
    """Нова сметка → id на корисникот, или ValueError со порака за ученикот. into: пробна сметка што станува вистинска."""
    name, email, password = str(username or "").strip(), str(email or "").strip(), str(password or "")
    key = _username(name)
    if not key:
        raise ValueError("Корисничкото име треба да има 3–40 знаци: букви, бројки, точка, цртичка, @ (без празни места).")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 254 or not email.isprintable():
        raise ValueError("Внеси исправна е-пошта.")
    if not 8 <= len(password) <= 200:
        raise ValueError("Лозинката треба да има најмалку 8 знаци.")
    salt = secrets.token_bytes(16)
    stored = f"{salt.hex()}${_hash(password, salt)}"
    try:
        if into is not None:
            conn.execute("UPDATE users SET name = ?, username = ?, email = ?, password = ? WHERE id = ?", (name, key, email, stored, into))
            return into
        # Корисникот од увозот уште нема сметка: првата регистрација го презема, со сите негови предмети и напредок.
        if conn.execute("UPDATE users SET name = ?, username = ?, email = ?, password = ? WHERE id = ? AND username IS NULL",
                        (name, key, email, stored, config.USER_ID)).rowcount:
            return config.USER_ID
        return conn.execute("INSERT INTO users (name, username, email, password, provider, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                            (name, key, email, stored, config.DEFAULT_PROVIDER, int(time.time()))).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("Ова корисничко име е зафатено.") from None


def login(conn, username, password):
    """→ id на корисникот, или None ако името или лозинката не се точни."""
    password = str(password or "")
    r = conn.execute("SELECT id, password FROM users WHERE username = ?", (_username(username),)).fetchone()
    if not r or len(password) > 200:
        return None
    salt, digest = r["password"].split("$")
    return r["id"] if hmac.compare_digest(digest, _hash(password, bytes.fromhex(salt))) else None


def open_session(conn, user_id):
    """→ токен за колачето; во базата стои само неговиот хеш."""
    token, t = secrets.token_urlsafe(32), int(time.time())
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (t,))
    conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)", (_token_hash(token), user_id, t + MAX_AGE))
    return token


def session_user(conn, token):
    r = conn.execute("SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                     (_token_hash(token), int(time.time()))).fetchone() if token else None
    return r[0] if r else None


def close_session(conn, token):
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
