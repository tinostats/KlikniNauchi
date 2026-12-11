"""Читање и пишување во базата. Чист Python (без FastAPI), за да може да се тестира самостојно.

Секоја функција прима отворена конекција `conn` и враќа обични dict/list.
"""
import sqlite3
import time
from pathlib import Path

from .db import row, rows


class NotFound(Exception):
    pass


class Forbidden(Exception):
    def __init__(self, message, citation=None):
        super().__init__(message)
        self.citation = citation


# ─────────────────────────────────────────────────────────────── корисник

def get_user(conn, user_id):
    u = row(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())
    if not u:
        raise NotFound("корисник")
    u.pop("password", None)
    return u


def update_user(conn, user_id, fields):
    allowed = {"name", "level", "consent_analytics", "provider"}
    sets = {k: v for k, v in fields.items() if k in allowed and v is not None}
    if sets:
        conn.execute(f"UPDATE users SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?",
                     (*sets.values(), user_id))
    return get_user(conn, user_id)


# ─────────────────────────────────────────────────────────────── предмети

OWNED = {       # параметар од патеката → дали е од предмет на корисникот
    "slug": "SELECT 1 FROM subjects WHERE slug = ? AND owner_id = ?",
    **{f"{t}_id": f"SELECT 1 FROM {t}s x JOIN subjects s ON s.id = x.subject_id WHERE x.id = ? AND s.owner_id = ?"
       for t in ("lesson", "material", "test")},
}


def check_owner(conn, user_id, params):
    """Туѓ предмет (или нешто од него) изгледа како да го нема: NotFound."""
    for key, value in params.items():
        if key in OWNED and not conn.execute(OWNED[key], (value, user_id)).fetchone():
            raise NotFound(value)


def _subject_row(conn, slug):
    s = row(conn.execute("SELECT * FROM subjects WHERE slug = ?", (slug,)).fetchone())
    if not s:
        raise NotFound(f"предмет {slug}")
    return s


def list_subjects(conn, user_id):
    out = []
    for s in rows(conn.execute("SELECT id, slug, title, level, source FROM subjects WHERE owner_id = ? ORDER BY id", (user_id,))):
        sid = s["id"]
        s["counts"] = {
            "lessons": conn.execute("SELECT COUNT(*) FROM lessons WHERE subject_id = ?", (sid,)).fetchone()[0],
            "steps": conn.execute("SELECT COALESCE(SUM(total_steps), 0) FROM lessons WHERE subject_id = ?", (sid,)).fetchone()[0],
            "steps_done": conn.execute(
                "SELECT COUNT(*) FROM progress p JOIN lessons l ON l.id = p.lesson_id WHERE l.subject_id = ? AND p.user_id = ?",
                (sid, user_id)).fetchone()[0],
            "modules": conn.execute("SELECT COUNT(*) FROM modules WHERE subject_id = ?", (sid,)).fetchone()[0],
            "tests": conn.execute("SELECT COUNT(*) FROM tests WHERE subject_id = ?", (sid,)).fetchone()[0],
            "materials": conn.execute("SELECT COUNT(*) FROM materials WHERE subject_id = ?", (sid,)).fetchone()[0],
            "lectures": conn.execute("SELECT COUNT(*) FROM lectures WHERE subject_id = ?", (sid,)).fetchone()[0],
            "srs_due": conn.execute(
                "SELECT COUNT(*) FROM srs_items WHERE subject_id = ? AND user_id = ? AND (due IS NULL OR due <= ?)",
                (sid, user_id, int(time.time()))).fetchone()[0],
        }
        active = conn.execute(
            "SELECT id, title FROM lessons WHERE subject_id = ? AND status = 'active' ORDER BY created_at DESC LIMIT 1",
            (sid,)).fetchone()
        s["active_lesson"] = dict(active) if active else None
        last = conn.execute("SELECT MAX(COALESCE(end_at, start_at)) FROM events WHERE subject_id = ? AND user_id = ?",
                            (sid, user_id)).fetchone()[0]
        s["last_activity"] = last
        out.append(s)
    return out


def get_subject(conn, slug, user_id):
    s = _subject_row(conn, slug)
    s.pop("folder", None)                       # патеката на дискот не му треба на фронтендот
    rules = s.pop("style_rules", None)
    s["has_notes"] = bool(rules)
    summary = next((x for x in list_subjects(conn, user_id) if x["id"] == s["id"]), {})
    s["counts"] = summary.get("counts", {})
    s["active_lesson"] = summary.get("active_lesson")
    return s


def get_subject_notes(conn, slug):
    s = _subject_row(conn, slug)
    return {"slug": slug, "notes": s.get("style_rules") or ""}


# ─────────────────────────────────────────────────────────────── содржина

def list_topics(conn, slug):
    s = _subject_row(conn, slug)
    ts = rows(conn.execute(
        "SELECT id, file, title, page, page_end, level, ord, exam_count FROM topics WHERE subject_id = ? ORDER BY ord",
        (s["id"],)))
    lessons_by_topic = {}
    for r in conn.execute(
            "SELECT DISTINCT st.topic_id, l.id, l.title FROM steps st JOIN lessons l ON l.id = st.lesson_id"
            " WHERE l.subject_id = ? AND st.topic_id IS NOT NULL", (s["id"],)):
        lessons_by_topic.setdefault(r[0], []).append({"id": r[1], "title": r[2]})
    for t in ts:
        t["lessons"] = lessons_by_topic.get(t["id"], [])
    return ts


# ─────────────────────────────────────────────────────────────── лекции

def list_lessons(conn, slug, user_id):
    s = _subject_row(conn, slug)
    out = rows(conn.execute(
        "SELECT id, title, status, total_steps, created_at, finished_at, parts FROM lessons WHERE subject_id = ?"
        " ORDER BY status = 'active' DESC, created_at DESC", (s["id"],)))
    for l in out:
        l["parts"] = [p.get("title", "") for p in (l.get("parts") or [])]
        l["steps_done"] = conn.execute("SELECT COUNT(*) FROM progress WHERE lesson_id = ? AND user_id = ?",
                                       (l["id"], user_id)).fetchone()[0]
    return out


STEP_COLUMNS = "idx, part, title, kind, file, page, note, explain, links, module, video, exam, topic_id"


def get_lesson(conn, lesson_id, user_id):
    l = row(conn.execute("SELECT l.*, s.slug AS subject_slug, s.title AS subject_title FROM lessons l"
                         " JOIN subjects s ON s.id = l.subject_id WHERE l.id = ?", (lesson_id,)).fetchone())
    if not l:
        raise NotFound(f"лекција {lesson_id}")
    done = {r[0]: r[1] for r in conn.execute(
        "SELECT step_idx, done_at FROM progress WHERE lesson_id = ? AND user_id = ?", (lesson_id, user_id))}
    steps = rows(conn.execute(f"SELECT {STEP_COLUMNS} FROM steps WHERE lesson_id = ? ORDER BY idx", (lesson_id,)))
    for st in steps:
        st["done"] = st["idx"] in done
        st["source"] = _citation(conn, l["subject_id"], st.get("file"), st.get("page"))
    parts = l.get("parts") or []
    for i, p in enumerate(parts):
        p["steps"] = [st for st in steps if st["part"] == i]
    l["parts"] = parts
    l["steps_done"] = len(done)
    l.pop("origin", None)
    return l


def _citation(conn, subject_id, file, page):
    """Изворот на чекорот: „наслов, стр. N“ + дали смее линк до документот."""
    if not file:
        return None
    m = conn.execute("SELECT id, title, public, citation, kind FROM materials WHERE subject_id = ? AND path = ?",
                     (subject_id, file)).fetchone()
    title = (m["citation"] or m["title"]) if m else Path(file).stem
    subj = conn.execute("SELECT source FROM subjects WHERE id = ?", (subject_id,)).fetchone()
    own = subj and subj["source"] == "user"     # своите материјали секогаш смее да ги отвори
    return {
        "label": f"{title}, стр. {page}" if page else title,
        "file": file,
        "page": page,
        "material_id": m["id"] if m else None,
        "linkable": bool(m) and (own or bool(m["public"])),
    }


def mark_step(conn, lesson_id, step_idx, user_id, done=True):
    exists = conn.execute("SELECT 1 FROM steps WHERE lesson_id = ? AND idx = ?", (lesson_id, step_idx)).fetchone()
    if not exists:
        raise NotFound(f"чекор {step_idx}")
    if done:
        conn.execute("INSERT OR REPLACE INTO progress (user_id, lesson_id, step_idx, done_at) VALUES (?, ?, ?, ?)",
                     (user_id, lesson_id, step_idx, int(time.time())))
    else:
        conn.execute("DELETE FROM progress WHERE user_id = ? AND lesson_id = ? AND step_idx = ?",
                     (user_id, lesson_id, step_idx))
    return {"lesson_id": lesson_id, "step_idx": step_idx, "done": done}


def set_cursor(conn, lesson_id, part, step):
    import json
    conn.execute("UPDATE lessons SET cursor = ? WHERE id = ?", (json.dumps({"lesson": part, "step": step}), lesson_id))
    return {"lesson_id": lesson_id, "cursor": {"lesson": part, "step": step}}


# ─────────────────────────────────────────────────────────────── модули, материјали, предавања

def list_modules(conn, slug):
    s = _subject_row(conn, slug)
    return rows(conn.execute("SELECT name, title FROM modules WHERE subject_id = ? ORDER BY name", (s["id"],)))


def get_module_html(conn, slug, name):
    s = _subject_row(conn, slug)
    r = conn.execute("SELECT html FROM modules WHERE subject_id = ? AND name = ?", (s["id"], name)).fetchone()
    if not r:
        raise NotFound(f"модул {name}")
    return r[0]


def list_materials(conn, slug):
    s = _subject_row(conn, slug)
    out = rows(conn.execute("SELECT id, kind, path, title, public, citation FROM materials WHERE subject_id = ?"
                            " ORDER BY kind, path", (s["id"],)))
    for m in out:
        m["linkable"] = s["source"] == "user" or bool(m["public"])
    return out


def material_file(conn, material_id):
    """Апсолутна патека до материјалот, само ако смее да се отвори и е навистина во папката на предметот."""
    r = conn.execute("SELECT m.path, m.public, m.citation, m.title, s.folder, s.source FROM materials m"
                     " JOIN subjects s ON s.id = m.subject_id WHERE m.id = ?", (material_id,)).fetchone()
    if not r:
        raise NotFound(f"материјал {material_id}")
    if r["source"] != "user" and not r["public"]:
        raise Forbidden("Материјалот не е јавно достапен.", citation=r["citation"] or r["title"])
    return _inside(r["folder"], r["path"])


def _inside(folder, rel):
    base = Path(folder).resolve()
    p = (base / rel).resolve()
    if base != p and base not in p.parents:
        raise Forbidden("Патеката е надвор од папката на предметот.")
    if not p.is_file():
        raise NotFound(f"датотеката {rel} ја нема на дискот")
    return p


def list_lectures(conn, slug):
    s = _subject_row(conn, slug)
    return rows(conn.execute(
        "SELECT id, num, title, duration, source_url, file IS NOT NULL AS has_video, transcript IS NOT NULL AS has_transcript"
        " FROM lectures WHERE subject_id = ? ORDER BY num", (s["id"],)))


def get_lecture(conn, slug, num):
    s = _subject_row(conn, slug)
    l = row(conn.execute("SELECT id, num, title, duration, source_url, transcript FROM lectures"
                         " WHERE subject_id = ? AND num = ?", (s["id"], num)).fetchone())
    if not l:
        raise NotFound(f"предавање {num}")
    return l


def lecture_file(conn, slug, num):
    s = _subject_row(conn, slug)
    r = conn.execute("SELECT file FROM lectures WHERE subject_id = ? AND num = ?", (s["id"], num)).fetchone()
    if not r or not r[0]:
        raise NotFound(f"видео за предавање {num}")
    return _inside(s["folder"], r[0])


# ─────────────────────────────────────────────────────────────── тестови

def list_tests(conn, slug, user_id):
    s = _subject_row(conn, slug)
    out = rows(conn.execute(
        "SELECT id, ext_id, title, kind, mode, duration_min, max_points, answer_key IS NOT NULL AS has_key,"
        " json_array_length(tasks) AS n_tasks, created_at FROM tests WHERE subject_id = ? ORDER BY created_at DESC",
        (s["id"],)))
    for t in out:
        best = conn.execute("SELECT MAX(score), COUNT(*) FROM attempts WHERE test_id = ? AND user_id = ?",
                            (t["id"], user_id)).fetchone()
        t["best_score"], t["attempts"] = best[0], best[1]
    return out


def get_test(conn, test_id, with_key=False):
    cols = "id, subject_id, ext_id, title, kind, mode, source, duration_min, max_points, tasks, created_at"
    if with_key:
        cols += ", answer_key"
    t = row(conn.execute(f"SELECT {cols} FROM tests WHERE id = ?", (test_id,)).fetchone())
    if not t:
        raise NotFound(f"тест {test_id}")
    t["has_key"] = conn.execute("SELECT answer_key IS NOT NULL FROM tests WHERE id = ?", (test_id,)).fetchone()[0] == 1
    return t


def list_attempts(conn, test_id, user_id):
    return rows(conn.execute(
        "SELECT id, started_at, finished_at, spent_min, score, max_points, grade FROM attempts"
        " WHERE test_id = ? AND user_id = ? ORDER BY finished_at DESC", (test_id, user_id)))


def get_attempt(conn, attempt_id, user_id):
    a = row(conn.execute("SELECT * FROM attempts WHERE id = ? AND user_id = ?", (attempt_id, user_id)).fetchone())
    if not a:
        raise NotFound(f"обид {attempt_id}")
    return a


# ─────────────────────────────────────────────────────────────── грешки, повторување, настани

def list_mistakes(conn, slug, user_id):
    s = _subject_row(conn, slug)
    return rows(conn.execute(
        "SELECT m.id, m.title, m.description, m.advice, m.source, m.source_id, m.points_lost, m.created_at,"
        " t.title AS topic FROM mistakes m LEFT JOIN topics t ON t.id = m.topic_id"
        " WHERE m.subject_id = ? AND m.user_id = ? ORDER BY m.created_at DESC", (s["id"], user_id)))


def list_srs(conn, slug, user_id, due_only=False):
    s = _subject_row(conn, slug)
    q = ("SELECT id, key, title, kind, note, explain, file, page, video, box, due, reviews, source, topic_id"
         " FROM srs_items WHERE subject_id = ? AND user_id = ?")
    args = [s["id"], user_id]
    if due_only:
        q += " AND (due IS NULL OR due <= ?)"
        args.append(int(time.time()))
    q += " ORDER BY due IS NOT NULL, due"
    return rows(conn.execute(q, args))


def add_event(conn, user_id, ev):
    kind = ev.get("kind")
    if not kind:
        raise ValueError("kind е задолжително")
    check_owner(conn, user_id, {k: v for k, v in (("slug", ev.get("subject")), ("lesson_id", ev.get("lesson_id"))) if v})
    subject_id = None
    if ev.get("subject"):
        subject_id = _subject_row(conn, ev["subject"])["id"]
    import json
    cur = conn.execute(
        "INSERT INTO events (user_id, subject_id, kind, start_at, end_at, lesson_id, step_idx, label, data)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, subject_id, kind, int(ev.get("start_at") or time.time()), ev.get("end_at"),
         ev.get("lesson_id"), ev.get("step_idx"), ev.get("label"),
         json.dumps(ev["data"], ensure_ascii=False) if ev.get("data") is not None else None))
    return {"id": cur.lastrowid}


def study_stats(conn, slug, user_id, days=60):
    """Минути учење и вежбање по ден за последните `days` дена (локално време од tz во логот не се чува: UTC+1)."""
    s = _subject_row(conn, slug)
    since = int(time.time()) - days * 86400
    out = {}
    for kind, start, end in conn.execute(
            "SELECT kind, start_at, end_at FROM events WHERE subject_id = ? AND user_id = ? AND kind IN ('study', 'practice')"
            " AND start_at >= ? AND end_at IS NOT NULL", (s["id"], user_id, since)):
        day = time.strftime("%Y-%m-%d", time.gmtime(start + 3600))
        d = out.setdefault(day, {"day": day, "study_min": 0, "practice_min": 0})
        d[f"{kind}_min"] += max(0, (end - start)) // 60
    return sorted(out.values(), key=lambda d: d["day"])
