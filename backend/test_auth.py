"""Проверка на најавата и одвоеноста на корисниците, со привремена база:  python3 backend/test_auth.py"""
import os
import sqlite3
import tempfile
from pathlib import Path

tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(DATA_DIR=tmp.name, DB_PATH=str(Path(tmp.name) / "app.db"), USER_ID="1")

from app import auth, config, db, repo, study                             # noqa: E402  (по околината)
from app.main import PUBLIC, app, user_id                                 # noqa: E402

# База од пред најавата: еден корисник, без username/password
sqlite3.connect(config.DB_PATH).executescript(
    "CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL, level TEXT NOT NULL DEFAULT 'faculty', consent_analytics INTEGER"
    " NOT NULL DEFAULT 0, provider TEXT NOT NULL DEFAULT 'claude', created_at INTEGER NOT NULL); INSERT INTO users (name, created_at) VALUES ('Тино', 1);")
db.migrate()
conn = db.connect()


def fails(f, *a, error=ValueError):
    try:
        f(*a)
    except error:
        return True
    return False


old = study.create_subject(conn, 1, "Стар предмет")
ana = auth.register(conn, "Ана", " ana@primer.mk ", "лозинка123")
assert ana == 1 and study.snapshot(conn, ana)["subject"]["slug"] == old, "првата сметка го презема корисникот од увозот"
boris = auth.register(conn, "boris", "boris@primer.mk", "lozinka456")
assert boris != ana
assert fails(auth.register, conn, "АНА", "a@primer.mk", "лозинка999"), "исто име со други букви"
assert fails(auth.register, conn, "vera", "v@primer.mk", "kratka") and fails(auth.register, conn, "a b", "v@primer.mk", "lozinka456")
assert fails(auth.register, conn, "vera", "bez-posta", "lozinka456") and fails(auth.register, conn, "vera", None, "lozinka456")
assert repo.get_user(conn, ana)["email"] == "ana@primer.mk" and repo.get_user(conn, boris)["email"] == "boris@primer.mk"

assert auth.login(conn, " ана ", "лозинка123") == ana
assert auth.login(conn, "ана", "погрешна1") is None and auth.login(conn, "нема", "лозинка123") is None and auth.login(conn, None, None) is None
assert "password" not in repo.get_user(conn, ana)

token = auth.open_session(conn, boris)
assert auth.session_user(conn, token) == boris and auth.session_user(conn, "x") is None and auth.session_user(conn, None) is None
conn.execute("UPDATE sessions SET expires_at = 1")
assert auth.session_user(conn, token) is None, "истечена сесија"
token = auth.open_session(conn, boris)
auth.close_session(conn, token)
assert auth.session_user(conn, token) is None, "одјава"

assert study.snapshot(conn, boris)["subjects"] == [] and repo.list_subjects(conn, boris) == []
study.command(conn, boris, {"cmd": "subject", "slug": old})
assert study.user(conn, boris)["current_subject_id"] is None, "туѓ предмет не се отвора"
lesson = conn.execute("INSERT INTO lessons (subject_id, title, status, parts, total_steps) SELECT id, 'Л', 'active', '[]', 0 FROM subjects").lastrowid
for params in ({"slug": old}, {"lesson_id": str(lesson)}):
    repo.check_owner(conn, ana, params)
    assert fails(repo.check_owner, conn, boris, params, error=repo.NotFound)
study.command(conn, boris, {"cmd": "settings", "key": "level", "value": "high"})
assert study.user(conn, boris)["level"] == "high", "Profile без ниеден предмет"

assert any(d.dependency is user_id for d in app.router.dependencies) and "/api/cmd" not in PUBLIC, "најавата важи за сите патеки"
conn.close()
print("✅ најава и корисници: во ред")
