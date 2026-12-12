"""Проверка на „Ти и колегите“ (анонимна споредба), со привремена база:  python3 backend/test_peers.py"""
import json
import os
import sqlite3
import tempfile
from pathlib import Path

tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(DATA_DIR=tmp.name, DB_PATH=str(Path(tmp.name) / "app.db"), USER_ID="1")

from app import analysis, auth, config, db, store, study                 # noqa: E402  (по околината)
from app.generate import insert_lesson                                    # noqa: E402

sqlite3.connect(config.DB_PATH).close()
db.migrate()
conn = db.connect()
users = [auth.register(conn, n, f"{n}@primer.mk", "лозинка123") for n in ("ana", "boris", "vera", "goce")]
ana, boris, vera, goce = users
slug = study.create_subject(conn, ana, "Реченици", "primary")
s = db.row(conn.execute("SELECT * FROM subjects WHERE slug = ?", (slug,)).fetchone())
steps = [{"title": t, "kind": "note", "explain": "текст", "file": "kniga.pdf", "page": i + 1} for i, t in enumerate("АБВГ")]
lid = insert_lesson(conn, s, {"title": "Видови реченици", "lessons": [{"title": "Дел", "steps": steps}]}, None, "тест")
conn.commit()


def peers(u):
    return analysis.analyze(conn, u)["peers"]


# необјавена: нема споредба
assert peers(ana) == {"n": 0, "shared": False}
store.publish(conn, lid, "Видови реченици", "")
conn.commit()
key = db.row(conn.execute("SELECT store_id FROM lessons WHERE id = ?", (lid,)).fetchone())["store_id"]
copy = {}
for u in (boris, vera, goce):
    store.take(conn, u, key)
    conn.commit()
    copy[u] = conn.execute("SELECT l.id, l.subject_id FROM lessons l JOIN subjects s ON s.id = l.subject_id WHERE l.store_id = ? AND s.owner_id = ?",
                           (key, u)).fetchone()


def study_(u, n_done, minutes, zeros=0, ones=0):
    l, sid = (lid, s["id"]) if u == ana else copy[u]
    for i in range(n_done):
        conn.execute("INSERT OR IGNORE INTO progress (user_id, lesson_id, step_idx, done_at) VALUES (?, ?, ?, 1)", (u, l, i))
    if minutes:
        conn.execute("INSERT INTO events (user_id, subject_id, kind, start_at, end_at, lesson_id, step_idx) VALUES (?, ?, 'step', 0, ?, ?, 0)",
                     (u, sid, minutes * 60, l))
    reviews = [[1, 0]] * zeros + [[1, 2]] * ones
    conn.execute("INSERT INTO srs_items (user_id, subject_id, key, title, box, reviews) VALUES (?, ?, 'kniga.pdf|2|Б', 'Б', 0, ?)",
                 (u, sid, json.dumps(reviews)))
    conn.commit()


# премалку луѓе што учеле: само бројка, без податоци
study_(boris, 2, 10, zeros=1)
p = peers(boris)
assert p["shared"] and p["n"] == 1 and p["need"] == 3 and "avg" not in p
study_(ana, 4, 20, ones=2)
assert "avg" not in peers(boris), "двајца не се доволно"
study_(vera, 1, 30, zeros=2, ones=1)
p = peers(boris)
assert p["n"] == 3 and p["me"] == {"pct": 50, "min": 10, "dontknow": 100}
assert p["avg"] == {"pct": round((100 + 25) / 2), "min": 25, "dontknow": round((0 + 200 / 3) / 2)}
assert p["ahead"] == 50, "Борис е пред Вера, зад Ана"
assert p["lessons"] == [{"title": "Видови реченици", "me": 50, "avg": 62, "me_min": 10, "avg_min": 25, "n": 3}]
assert p["hard"] == [{"title": "Б", "lesson": "Видови реченици", "rate": 50, "why": "„Не знаев“ на картичката"}]
assert "ana" not in json.dumps(p) and "vera" not in json.dumps(p), "без имиња"
# Гоце уште не учел: не се брои и не го спушта просекот; тој сепак ја гледа споредбата
p = peers(goce)
assert p["n"] == 4 and p["me"]["pct"] == 0 and p["ahead"] == 0 and p["avg"]["pct"] == round((100 + 50 + 25) / 3)
# погрешни одговори во модулите (answers) се бројат за најтешко
conn.execute("INSERT INTO answers (lesson_id, step_idx, question, n_right, n_wrong) VALUES (?, 2, 'q', 2, 6)", (lid,))
conn.commit()
assert peers(boris)["hard"][0] == {"title": "В", "lesson": "Видови реченици", "rate": 75, "why": "погрешни одговори"}
print("✅ Ти и колегите: во ред")
