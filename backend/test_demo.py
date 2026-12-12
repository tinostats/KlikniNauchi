"""Проверка на јавното демо (seed, пробна сметка, /javno, качување), со привремена папка:  python3 backend/test_demo.py"""
import io
import os
import sqlite3
import tarfile
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(DATA_DIR=tmp.name, DB_PATH=str(Path(tmp.name) / "app.db"), SEED_DB=str(REPO / "seed" / "app.db"),
                  GUEST_DEMO="1", DEMO_OWNER="1", USER_ID="1")

from app import auth, config, db, demo, store                       # noqa: E402  (по околината)

assert config.SEED_DB.exists(), "seed/app.db: прво python3 scripts/make_seed.py"
demo.prepare()
db.migrate()
conn = db.connect()
data = Path(tmp.name)

# seed: папките се во DATA_DIR, нема лични податоци
for slug, folder in conn.execute("SELECT slug, folder FROM subjects"):
    assert folder == f"{data}/subjects/{slug}", folder
assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
assert conn.execute("SELECT email FROM users").fetchone()[0] is None
for t in ("progress", "events", "chats", "sessions", "srs_items"):
    assert conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0, t
libs = demo.libraries(conn)
assert len(libs) >= 2 and demo.enabled(conn), libs

# дел од јавните материјали „качени“ преку tar (другите ги нема: пробната сметка сепак се прави)
pub = conn.execute("SELECT s.slug, m.path FROM materials m JOIN subjects s ON s.id = m.subject_id WHERE m.public = 1 AND m.kind != 'recording'").fetchall()
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w") as t:
    for slug, rel in pub[:3]:
        b = f"pdf {rel}".encode()
        ti = tarfile.TarInfo(f"subjects/{slug}/{rel}"); ti.size = len(b); t.addfile(ti, io.BytesIO(b))
    evil = tarfile.TarInfo("../izlez.txt"); evil.size = 1; t.addfile(evil, io.BytesIO(b"x"))
(data / "up.tar").write_bytes(buf.getvalue())
try:
    demo.extract(data / "up.tar")
    raise SystemExit("патека надвор од DATA_DIR не смее да помине")
except tarfile.TarError:
    pass
assert not (data.parent / "izlez.txt").exists()
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w") as t:
    for slug, rel in pub[:3]:
        b = f"pdf {rel}".encode()
        ti = tarfile.TarInfo(f"subjects/{slug}/{rel}"); ti.size = len(b); t.addfile(ti, io.BytesIO(b))
(data / "up.tar").write_bytes(buf.getvalue())
assert demo.extract(data / "up.tar") == 3

# пробна сметка: сите демо-курсеви со лекциите, фајлови како тврди врски
g = demo.new_guest(conn)
assert demo.is_guest(conn, g) and not demo.is_guest(conn, 1)
mine = conn.execute("SELECT id, slug, from_subject_id, folder FROM subjects WHERE owner_id = ?", (g,)).fetchall()
assert len(mine) == len(libs), mine
for sid, slug, src, folder in mine:
    a = conn.execute("SELECT COUNT(*) FROM lessons WHERE subject_id = ? AND total_steps > 0", (src,)).fetchone()[0]
    b = conn.execute("SELECT COUNT(*) FROM lessons WHERE subject_id = ?", (sid,)).fetchone()[0]
    assert a == b, (slug, a, b)
s0, rel0 = pub[0]
copy = next(Path(f) / rel0 for _, _, src, f in mine if conn.execute("SELECT slug FROM subjects WHERE id = ?", (src,)).fetchone()[0] == s0)
assert copy.is_file() and os.stat(copy).st_ino == os.stat(data / "subjects" / s0 / rel0).st_ino, copy
for sid, slug, src, folder in mine:       # отворена е истата лекција како кај авторот
    a = conn.execute("SELECT store_id FROM lessons WHERE subject_id = ? AND status = 'active'", (src,)).fetchone()
    b = conn.execute("SELECT store_id FROM lessons WHERE subject_id = ? AND status = 'active'", (sid,)).fetchall()
    assert len(b) == 1 and (not a or b[0][0] == a[0]), (slug, a, b)
cur = conn.execute("SELECT current_subject_id FROM users WHERE id = ?", (g,)).fetchone()[0]
assert cur in [m[0] for m in mine]
g2 = demo.new_guest(conn)                  # втор гостин: свои копии, исти фајлови
assert conn.execute("SELECT COUNT(*) FROM subjects WHERE owner_id = ?", (g2,)).fetchone()[0] == len(libs)

# пробната сметка станува вистинска, со истите предмети
uid = auth.register(conn, "marija", "marija@primer.mk", "лозинка123", into=g)
assert uid == g and not demo.is_guest(conn, g) and auth.login(conn, "marija", "лозинка123") == g
assert auth.login(conn, "klikni-nauchi", "") is None
conn.commit()

# /javno
html = demo.catalog(conn)
for sid, title in conn.execute("SELECT id, json_extract(store, '$.title') FROM subjects WHERE owner_id = 1"):
    assert title in html, title
sid, lid, title = conn.execute("SELECT s.id, l.id, l.title FROM lessons l JOIN subjects s ON s.id = l.subject_id WHERE s.owner_id = 1 AND l.total_steps > 0").fetchone()
page = demo.lesson_page(conn, sid, lid)
assert page and title.split("(")[0].strip()[:20] in page and "class='step'" in page
assert demo.lesson_page(conn, mine[0][0], lid) is None            # туѓа (гостинска) копија не е јавна

# ограничување на нови сметки
assert all(demo.allowed("1.2.3.4") for _ in range(demo.GUESTS_PER_HOUR)) and not demo.allowed("1.2.3.4")
print("test_demo: ok")
