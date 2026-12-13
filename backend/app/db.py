"""Конекција до SQLite и помошни функции. Само стандардна библиотека."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config

SCHEMA = config.REPO / "db" / "schema.sql"

# Колони додадени по првата верзија на шемата: стара база добива ги добива при стартување.
ADDED_COLUMNS = [
    ("users", "current_subject_id", "INTEGER"),
    ("users", "study_active", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "terms_accepted", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "weekly_goal_min", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "settings", "TEXT"),
    ("users", "activity", "TEXT"),
    ("users", "username", "TEXT"),                           # најава
    ("users", "password", "TEXT"),
    ("users", "email", "TEXT"),
    ("lessons", "complete", "INTEGER NOT NULL DEFAULT 0"),
    ("events", "tz", "INTEGER NOT NULL DEFAULT 3600"),
    ("subjects", "grade", "INTEGER"),                        # одделение / година (основно 1–9, средно 1–4)
    ("subject_state", "register", "INTEGER NOT NULL DEFAULT 0"),   # јазик: −1 поедноставно, 0 за возраста, +1 постручно
    ("subjects", "program", "TEXT"),                         # наставната програма (БРО) / силабус, прочитана: JSON со подрачја и стандарди
    ("steps", "standard", "TEXT"),                           # кои стандарди од програмата ги покрива чекорот: „1.4.2, 1.4.3“
    ("steps", "code", "TEXT"),                               # задача со код: јазик, почеток, решение и 3 теста (JSON)
    ("materials", "role", "TEXT"),                           # за програма: official (БРО / силабус) | school (школска, дополнителна)
    ("materials", "data", "TEXT"),                           # прочитаната програма (JSON), за секоја програма посебно
    ("subjects", "toc_mode", "TEXT"),                        # содржината: program (по програмата) | lit (по литературата); празно = по нивото
    ("lessons", "lang", "TEXT"),                             # јазикот на кој е направена лекцијата (Профил → 🌐); празно = македонски
    ("subjects", "from_subject_id", "INTEGER"),              # направен со земање од Store: предметот на авторот
    ("subjects", "store_id", "TEXT"),                        # иста за објавениот предмет (Library) и сите негови копии од Store
    ("subjects", "store", "TEXT"),                           # објавен: {title, about, at}
    ("lessons", "store_id", "TEXT"),                         # иста за лекцијата и сите нејзини копии од Store
    ("lessons", "store", "TEXT"),                            # објавена: {title, about, at}
    ("lessons", "author_id", "INTEGER REFERENCES users(id)"),   # копија од Store: кој ја направил
    ("subjects", "goals", "TEXT"),                           # неформална едукација: JSON [id од announcements]
]


def connect(path: Path = None) -> sqlite3.Connection:
    p = Path(path or config.DB_PATH)
    if not p.exists():
        raise FileNotFoundError(f"Ја нема базата {p}. Прво: python3 scripts/import_study.py")
    conn = sqlite3.connect(p, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def migrate(path: Path = None) -> None:
    """Ги додава новите табели и колони во постоечка база, без да брише ништо."""
    conn = connect(path)
    try:
        for table, column, ddl in ADDED_COLUMNS:
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            if cols and column not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


@contextmanager
def session(path: Path = None):
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


JSON_COLUMNS = {
    "background", "exam_summary", "parts", "cursor", "links", "video", "exam", "tasks", "answer_key",
    "answers", "answer_images", "review", "reviews", "data", "settings", "activity", "program", "code", "store",
}


def row(r: sqlite3.Row):
    """sqlite3.Row → dict, со JSON колоните декодирани."""
    if r is None:
        return None
    out = {}
    for k in r.keys():
        v = r[k]
        if k in JSON_COLUMNS and isinstance(v, str):
            try:
                v = json.loads(v)
            except ValueError:
                pass
        out[k] = v
    return out


def rows(rs):
    return [row(r) for r in rs]
