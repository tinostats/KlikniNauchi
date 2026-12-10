"""Конекција до SQLite и помошни функции. Само стандардна библиотека."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config


def connect(path: Path = None) -> sqlite3.Connection:
    p = Path(path or config.DB_PATH)
    if not p.exists():
        raise FileNotFoundError(f"Ја нема базата {p}. Прво: python3 scripts/import_study.py")
    conn = sqlite3.connect(p, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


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
    "answers", "answer_images", "review", "reviews", "data",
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
