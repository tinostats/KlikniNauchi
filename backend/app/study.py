"""Придружната апликација (Study) од PdfCraft, пренесена на сервер со база.

Ја прави истата состојба (`/api/state`) што ја правеше PdfCraft (`study_ui.rs` → `snapshot`) и ги извршува
истите команди (`/api/cmd` → `command`), така што оригиналниот `companion.html` работи без промени во логиката.
Наместо папката `.study/` на предметот, сè се чита и пишува во базата: оригиналите не се допираат.
"""
import json
import os
import re
import time
from pathlib import Path

from . import config
from .db import row, rows

BOX_DAYS = [1, 3, 7, 14, 30, 60]          # store.rs: интервали на повторување по ниво
DEFAULT_SETTINGS = {"lesson_model": "opus", "chat_model": "sonnet", "review_model": "opus", "calendar_all": False}
KIND_LABEL = {"definition": "Дефиниција", "theorem": "Теорема", "proof": "Доказ", "example": "Пример",
              "exercise": "Задача", "note": "Белешка"}
UPLOADS = config.DATA_DIR / "uploads"

_status = {}                               # user_id → (порака, кога): кратко известување во горната лента


def now():
    return int(time.time())


def local_tz():
    return int(time.localtime().tm_gmtoff)


def set_status(user_id, text):
    _status[user_id] = (text, now())


def get_status(user_id):
    s = _status.get(user_id)
    if s and now() - s[1] < 20:
        return s[0]
    return None


def dumps(v):
    return None if v is None else json.dumps(v, ensure_ascii=False)


# ─────────────────────────────────────────────────────────────── корисник и предмет

def user(conn, user_id):
    u = row(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())
    u["settings"] = {**DEFAULT_SETTINGS, **(u.get("settings") or {})}
    return u


def current_subject(conn, u):
    s = None
    if u.get("current_subject_id"):
        s = row(conn.execute("SELECT * FROM subjects WHERE id = ?", (u["current_subject_id"],)).fetchone())
    if not s:
        s = row(conn.execute("SELECT * FROM subjects ORDER BY id LIMIT 1").fetchone())
        if s:
            conn.execute("UPDATE users SET current_subject_id = ? WHERE id = ?", (s["id"], u["id"]))
    return s


def active_lesson(conn, subject_id):
    return row(conn.execute(
        "SELECT * FROM lessons WHERE subject_id = ? AND status = 'active' ORDER BY created_at DESC, id DESC LIMIT 1",
        (subject_id,)).fetchone())


def load_script(conn, lesson):
    """Лекцијата во обликот на `lesson.json`: {title, background, exam_summary, lessons:[{title, background, steps}]}."""
    parts = lesson.get("parts") or []
    out = [{"title": p.get("title", ""), "background": p.get("background") or [], "steps": []} for p in parts]
    for st in rows(conn.execute(
            "SELECT idx, part, title, kind, file, page, note, explain, links, module, video, exam FROM steps"
            " WHERE lesson_id = ? ORDER BY idx", (lesson["id"],))):
        part = st.pop("part")
        st.pop("idx")
        st["rects"] = []
        while part >= len(out):
            out.append({"title": "", "background": [], "steps": []})
        out[part]["steps"].append(st)
    return {"title": lesson["title"], "background": lesson.get("background") or [],
            "exam_summary": lesson.get("exam_summary") or [], "lessons": out}


def flat_index(script, cursor):
    """{lesson, step} → глобален индекс (како `index_of` во study_ui.rs)."""
    if not cursor:
        return 0
    li, si = int(cursor.get("lesson", 0)), int(cursor.get("step", 0))
    base = sum(len(l["steps"]) for l in script["lessons"][:li])
    return base + si if li < len(script["lessons"]) and si < len(script["lessons"][li]["steps"]) else 0


def cursor_at(script, index):
    """Глобален индекс → {lesson, step}, или None надвор од скриптата."""
    if index < 0:
        return None
    for li, l in enumerate(script["lessons"]):
        if index < len(l["steps"]):
            return {"lesson": li, "step": index}
        index -= len(l["steps"])
    return None


def step_at(script, index):
    c = cursor_at(script, index)
    return script["lessons"][c["lesson"]]["steps"][c["step"]] if c else None


def total_steps(script):
    return sum(len(l["steps"]) for l in script["lessons"])


# ─────────────────────────────────────────────────────────────── состојба (snapshot)

def snapshot(conn, user_id, job=None):
    u = user(conn, user_id)
    subj = current_subject(conn, u)
    if not subj:
        return {"v": 1, "web": True, "now": now(), "tz": local_tz(), "subjects": [], "user": public_user(u)}
    sid = subj["id"]
    settings = u["settings"]
    lesson = active_lesson(conn, sid)
    script = load_script(conn, lesson) if lesson else None
    cursor = flat_index(script, lesson.get("cursor")) if script else None
    done = sorted(r[0] for r in conn.execute(
        "SELECT step_idx FROM progress WHERE user_id = ? AND lesson_id = ?", (user_id, lesson["id"]))) if lesson else []
    cur_step = step_at(script, cursor or 0) if script else None
    main = subj.get("main_file") or ""
    file = (cur_step or {}).get("file") or main

    t = now()
    since = t - 120 * 86400
    log = [log_entry(r) for r in rows(conn.execute(
        "SELECT kind, start_at, end_at, tz, label, data FROM events WHERE user_id = ? AND subject_id = ?"
        " AND kind IN ('study', 'practice', 'exam') AND end_at IS NOT NULL AND end_at >= ? ORDER BY start_at",
        (user_id, sid, since)))]
    log_all = None
    if settings.get("calendar_all"):
        log_all = [dict(log_entry(r), subject=r["subject"]) for r in rows(conn.execute(
            "SELECT e.kind, e.start_at, e.end_at, e.tz, e.label, e.data, s.title AS subject FROM events e"
            " JOIN subjects s ON s.id = e.subject_id WHERE e.user_id = ? AND e.kind IN ('study', 'practice', 'exam')"
            " AND e.end_at IS NOT NULL ORDER BY e.start_at", (user_id,)))]

    act = u.get("activity")
    cards = srs_cards(conn, user_id, sid)
    return {
        "v": 1,
        "web": True,
        "root": subj["slug"],
        "rootName": subj["title"],
        "subject": {"slug": subj["slug"], "title": subj["title"], "level": subj["level"], "source": subj["source"]},
        "file": os.path.basename(file) if file else "",
        "filePath": file or main,
        "mainFile": main,
        "page": (cur_step or {}).get("page") or 1,
        "pages": None,
        "hud": True,
        "active": bool(u.get("study_active")),
        "cursor": cursor,
        "script": script,
        "done": done,
        "toc": [[r[0], r[1], r[2]] for r in conn.execute(
            "SELECT title, level, page FROM topics WHERE subject_id = ? AND file = ? AND page IS NOT NULL ORDER BY ord",
            (sid, main))],
        "chat": [[bool(r[0]), r[1]] for r in conn.execute(
            "SELECT me, text FROM chats WHERE user_id = ? AND subject_id = ? ORDER BY id", (user_id, sid))],
        "job": job,
        "paused": None,
        "status": get_status(user_id),
        "activity": {"kind": act["kind"], "start": act["start"], "tz": act.get("tz", local_tz())} if act else None,
        "now": t,
        "tz": local_tz(),
        "log": log,
        "history": history(conn, user_id, sid),
        "lectures": [{"lecture": r[0], "title": r[1], "file": r[2], "duration": r[3], "source": r[4],
                      "transcript": f".study/transcripts/{r[0]}.txt"} for r in conn.execute(
            "SELECT num, title, file, duration, source_url FROM lectures WHERE subject_id = ? ORDER BY num", (sid,))],
        "play": None,
        "selection": None,
        "srs": cards,
        "srsDue": sum(1 for c in cards if (c["due"] or 0) <= t),
        "exams": list_exams(conn, user_id, subj),
        "pastExams": [r[0] for r in conn.execute(
            "SELECT path FROM materials WHERE subject_id = ? AND kind = 'test' AND lower(path) LIKE '%.pdf' ORDER BY path",
            (sid,))],
        "examRunning": act.get("exam") if act and act.get("kind") == "exam" else None,
        "settings": settings,
        "logAll": log_all,
        "backupDir": str(config.DB_PATH),
        # — ново во Кликни Научи —
        "user": public_user(u),
        "subjects": subjects_summary(conn, user_id, sid),
        "week": week_minutes(conn, user_id, act),
        "vezilka": bool(config.VEZILKA_BASE_URL and config.VEZILKA_API_KEY),
    }


def log_entry(r):
    data = r.get("data") or {}
    return {"start": r["start_at"], "end": r["end_at"], "tz": r.get("tz") or 3600, "kind": r["kind"],
            "folder": "", "lesson": r.get("label") or "", "review": data.get("review") if isinstance(data, dict) else None}


def public_user(u):
    return {k: u.get(k) for k in ("name", "level", "provider", "consent_analytics", "terms_accepted", "weekly_goal_min")}


def history(conn, user_id, sid):
    out = []
    for l in rows(conn.execute(
            "SELECT id, title, parts, total_steps, complete, finished_at FROM lessons WHERE subject_id = ? AND status = 'archived'"
            " ORDER BY COALESCE(finished_at, 0), id", (sid,))):
        done = conn.execute("SELECT COUNT(*) FROM progress WHERE user_id = ? AND lesson_id = ?", (user_id, l["id"])).fetchone()[0]
        out.append({"finished": l["finished_at"] or 0, "title": l["title"], "lessons": [p.get("title", "") for p in l["parts"] or []],
                    "archive": str(l["id"]), "complete": bool(l["complete"]), "done": done, "total": l["total_steps"]})
    return out


def srs_cards(conn, user_id, sid):
    out = []
    for c in rows(conn.execute(
            "SELECT key, title, kind, note, explain, file, page, video, box, due, reviews, source FROM srs_items"
            " WHERE user_id = ? AND subject_id = ? ORDER BY COALESCE(due, 0)", (user_id, sid))):
        c["due"] = c["due"] or 0
        c["video"] = c["video"] or []
        c["reviews"] = c["reviews"] or []
        c["kind"] = c["kind"] or ""
        c["note"] = c["note"] or ""
        c["explain"] = c["explain"] or ""
        c["source"] = c["source"] or ""
        out.append(c)
    return out


def subjects_summary(conn, user_id, current_id):
    t = now()
    out = []
    for s in rows(conn.execute("SELECT id, slug, title, level, source FROM subjects ORDER BY id")):
        sid = s.pop("id")
        al = conn.execute("SELECT id, title, total_steps FROM lessons WHERE subject_id = ? AND status = 'active'"
                          " ORDER BY created_at DESC LIMIT 1", (sid,)).fetchone()
        s.update({
            "current": sid == current_id,
            "lessons": conn.execute("SELECT COUNT(*) FROM lessons WHERE subject_id = ?", (sid,)).fetchone()[0],
            "steps": conn.execute("SELECT COALESCE(SUM(total_steps), 0) FROM lessons WHERE subject_id = ?", (sid,)).fetchone()[0],
            "done": conn.execute("SELECT COUNT(*) FROM progress p JOIN lessons l ON l.id = p.lesson_id"
                                 " WHERE l.subject_id = ? AND p.user_id = ?", (sid, user_id)).fetchone()[0],
            "tests": conn.execute("SELECT COUNT(*) FROM tests WHERE subject_id = ?", (sid,)).fetchone()[0],
            "lectures": conn.execute("SELECT COUNT(*) FROM lectures WHERE subject_id = ?", (sid,)).fetchone()[0],
            "modules": conn.execute("SELECT COUNT(*) FROM modules WHERE subject_id = ?", (sid,)).fetchone()[0],
            "due": conn.execute("SELECT COUNT(*) FROM srs_items WHERE subject_id = ? AND user_id = ? AND COALESCE(due, 0) <= ?",
                                (sid, user_id, t)).fetchone()[0],
            "last": conn.execute("SELECT MAX(COALESCE(end_at, start_at)) FROM events WHERE subject_id = ? AND user_id = ?",
                                 (sid, user_id)).fetchone()[0],
            "active_lesson": al[1] if al else None,
        })
        if al:
            s["active_done"] = conn.execute("SELECT COUNT(*) FROM progress WHERE lesson_id = ? AND user_id = ?",
                                            (al[0], user_id)).fetchone()[0]
            s["active_total"] = al[2]
        out.append(s)
    return out


def week_minutes(conn, user_id, act):
    """Минути учење и задачи од понеделник наваму, сите предмети (за неделната цел во Profile)."""
    tz = local_tz()
    t = now()
    lt = time.gmtime(t + tz)
    monday = t - ((lt.tm_wday * 86400) + lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec)
    study = practice = 0
    for kind, a, b in conn.execute("SELECT kind, start_at, end_at FROM events WHERE user_id = ? AND end_at >= ?"
                                   " AND kind IN ('study', 'practice', 'exam')", (user_id, monday)):
        m = max(0, (b - max(a, monday)) // 60)
        if kind == "study":
            study += m
        else:
            practice += m
    if act:
        m = max(0, (t - max(act["start"], monday)) // 60)
        if act["kind"] == "study":
            study += m
        else:
            practice += m
    return {"study": study, "practice": practice}


# ─────────────────────────────────────────────────────────────── колоквиуми

def exam_row(conn, sid, ext_id):
    return row(conn.execute("SELECT * FROM tests WHERE subject_id = ? AND ext_id = ?", (sid, str(ext_id))).fetchone())


def last_attempt(conn, test_id, user_id):
    return row(conn.execute("SELECT * FROM attempts WHERE test_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1",
                            (test_id, user_id)).fetchone())


def upload_dir(subj, ext_id):
    return UPLOADS / subj["slug"] / str(ext_id)


def answer_names(subj, ext_id, attempt):
    names = {os.path.basename(p) for p in (attempt or {}).get("answer_images") or []}
    d = upload_dir(subj, ext_id)
    if d.is_dir():
        names.update(p.name for p in d.iterdir() if p.is_file())
    return sorted(names)


def answer_file(subj, ext_id, name):
    """Слика од решенијата: прво прикачените тука, па оригиналната папка (само читање)."""
    if not name or "/" in name or "\\" in name or name.startswith("."):
        return None
    for base in (upload_dir(subj, ext_id), Path(subj["folder"] or "/nonexistent") / ".study" / "exams" / str(ext_id) / "answers"):
        p = base / name
        if p.is_file():
            return p
    return None


def paper(t, a):
    return {"id": t["ext_id"], "title": t["title"], "kind": t["kind"], "source": t["source"],
            "duration_min": t["duration_min"] or 90, "max_points": t["max_points"] or 0, "tasks": t["tasks"] or [],
            "started": (a or {}).get("started_at"), "submitted": (a or {}).get("finished_at"),
            "spent_min": (a or {}).get("spent_min")}


def list_exams(conn, user_id, subj):
    out = []
    for t in rows(conn.execute("SELECT * FROM tests WHERE subject_id = ?", (subj["id"],))):
        a = last_attempt(conn, t["id"], user_id)
        rev = (a or {}).get("review") or None
        out.append({"id": t["ext_id"], "title": t["title"], "kind": t["kind"], "source": t["source"],
                    "duration_min": t["duration_min"] or 90, "started": (a or {}).get("started_at"),
                    "submitted": (a or {}).get("finished_at"), "spent_min": (a or {}).get("spent_min"),
                    "answers": len(answer_names(subj, t["ext_id"], a)),
                    "score": rev.get("score") if rev else None, "max": rev.get("max") if rev else None,
                    "grade": rev.get("grade") if rev else None, "reviewed": bool(rev)})
    out.sort(key=lambda e: str(e["id"]), reverse=True)
    return out


def exam_detail(conn, user_id, ext_id):
    u = user(conn, user_id)
    subj = current_subject(conn, u)
    t = exam_row(conn, subj["id"], ext_id) if subj else None
    if not t:
        return None
    a = last_attempt(conn, t["id"], user_id)
    key = {"tasks": t["answer_key"]} if t.get("answer_key") else None
    return {"exam": paper(t, a), "review": (a or {}).get("review") or None, "key": key,
            "answers": answer_names(subj, ext_id, a)}


def save_upload(conn, user_id, ext_id, name, body):
    u = user(conn, user_id)
    subj = current_subject(conn, u)
    if not subj or not exam_row(conn, subj["id"], ext_id) or not body:
        return None
    base = os.path.basename(name or "")
    clean = re.sub(r"[^\w.\-]", "_", base)[:120].lstrip(".")
    clean = f"{int(time.time() * 1000)}-{clean or 'slika.jpg'}"
    d = upload_dir(subj, ext_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / clean).write_bytes(body)
    return clean


# ─────────────────────────────────────────────────────────────── датотеки за прегледувачот

def material_path(conn, user_id, rel):
    """PDF/материјал по релативна патека, само ако е во материјалите на предметот и смее да се отвори."""
    subj = current_subject(conn, user(conn, user_id))
    if not subj or not rel:
        return None
    m = conn.execute("SELECT public FROM materials WHERE subject_id = ? AND path = ?", (subj["id"], rel)).fetchone()
    if not m or (subj["source"] != "user" and not m[0]):
        return None
    base = Path(subj["folder"]).resolve()
    p = (base / rel).resolve()
    if base not in p.parents or not p.is_file():
        return None
    return p


def lecture_path(conn, user_id, num):
    subj = current_subject(conn, user(conn, user_id))
    r = conn.execute("SELECT file FROM lectures WHERE subject_id = ? AND num = ?", (subj["id"], num)).fetchone() if subj else None
    if not r or not r[0]:
        return None
    base = Path(subj["folder"]).resolve()
    p = (base / r[0]).resolve()
    return p if base in p.parents and p.is_file() else None


TS_LINE = re.compile(r"^\[(?:(\d+):)?(\d+):(\d{2})\]\s*(.*)$")


def transcript(conn, user_id, num):
    """`[mm:ss] текст` по ред → {segments:[{start, end, text}]} (како `.study/transcripts/NN.json`)."""
    subj = current_subject(conn, user(conn, user_id))
    r = conn.execute("SELECT transcript, duration FROM lectures WHERE subject_id = ? AND num = ?",
                     (subj["id"], num)).fetchone() if subj else None
    if not r or not r[0]:
        return None
    segs = []
    for line in r[0].splitlines():
        m = TS_LINE.match(line.strip())
        if m:
            h, mm, ss, text = m.groups()
            segs.append({"start": int(h or 0) * 3600 + int(mm) * 60 + int(ss), "text": text})
    for i, s in enumerate(segs):
        s["end"] = segs[i + 1]["start"] if i + 1 < len(segs) else (r[1] or s["start"] + 5)
    return {"lecture": num, "segments": segs}


def module_html(conn, user_id, name):
    subj = current_subject(conn, user(conn, user_id))
    r = conn.execute("SELECT html FROM modules WHERE subject_id = ? AND name = ?", (subj["id"], name)).fetchone() if subj else None
    return r[0] if r else None


# ─────────────────────────────────────────────────────────────── команди

class Ctx:
    """Една команда: конекција, корисник, отворениот предмет и активната лекција."""

    def __init__(self, conn, user_id):
        self.conn = conn
        self.uid = user_id
        self.u = user(conn, user_id)
        self.subj = current_subject(conn, self.u)
        self.lesson = active_lesson(conn, self.subj["id"]) if self.subj else None
        self.script = load_script(conn, self.lesson) if self.lesson else None

    def cursor(self):
        return flat_index(self.script, self.lesson.get("cursor")) if self.script else 0

    def lesson_title(self):
        if not self.script:
            return ""
        c = cursor_at(self.script, self.cursor())
        return self.script["lessons"][c["lesson"]]["title"] if c else self.script["title"]


def save_user(ctx, **fields):
    sets = ", ".join(f"{k} = ?" for k in fields)
    ctx.conn.execute(f"UPDATE users SET {sets} WHERE id = ?", (*fields.values(), ctx.uid))
    ctx.u.update(fields)


def set_activity(ctx, kind, exam=None):
    """Го затвора блокот што тече во дневникот и почнува `kind` (или ништо). Како `set_activity` + `flush`."""
    act = ctx.u.get("activity")
    if isinstance(act, str):
        act = json.loads(act)
    if (act or {}).get("kind") == kind and (act or {}).get("subject_id") == (ctx.subj or {}).get("id"):
        return
    if act:
        end = now()
        if end - act["start"] >= 30:
            label = ctx.lesson_title()
            if act.get("kind") == "exam" and act.get("exam"):
                t = exam_row(ctx.conn, act.get("subject_id"), act["exam"])
                label = (t or {}).get("title") or "Колоквиум"
            ctx.conn.execute(
                "INSERT INTO events (user_id, subject_id, kind, start_at, end_at, tz, label, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ctx.uid, act.get("subject_id"), act["kind"], act["start"], end, act.get("tz", local_tz()), label,
                 dumps({"review": act["exam"]}) if act.get("exam") else None))
    new = {"kind": kind, "start": now(), "tz": local_tz(), "subject_id": (ctx.subj or {}).get("id"), "exam": exam} if kind else None
    save_user(ctx, activity=dumps(new))
    ctx.u["activity"] = new


def go_to(ctx, index):
    c = cursor_at(ctx.script, index) if ctx.script else None
    if c:
        ctx.conn.execute("UPDATE lessons SET cursor = ? WHERE id = ?", (dumps(c), ctx.lesson["id"]))
        ctx.lesson["cursor"] = c
    return c


def start(ctx):
    save_user(ctx, study_active=1)
    set_activity(ctx, "study")


def archive_current(ctx, finished):
    if not ctx.lesson:
        return
    ctx.conn.execute("UPDATE lessons SET status = 'archived', finished_at = ?, complete = ? WHERE id = ?",
                     (now(), 1 if finished else 0, ctx.lesson["id"]))
    ctx.lesson, ctx.script = None, None


def grade_card(card, grade):
    t = now()
    level = int(card.get("box") or 0)
    if grade == 0:
        level, due = 0, t + 86400
    elif grade == 1:
        level, due = max(0, level - 1), t + 2 * 86400
    else:
        level = min(5, level + 1)
        due = t + BOX_DAYS[level] * 86400
    reviews = card.get("reviews") or []
    if isinstance(reviews, str):
        reviews = json.loads(reviews)
    reviews.append([t, min(2, grade)])
    return level, due, reviews


def rate_step(ctx, index, grade):
    st = step_at(ctx.script, index) if ctx.script else None
    if not st:
        return
    key = f"{st.get('file') or ''}|{st.get('page') or 0}|{st['title']}"
    old = row(ctx.conn.execute("SELECT * FROM srs_items WHERE user_id = ? AND subject_id = ? AND key = ?",
                               (ctx.uid, ctx.subj["id"], key)).fetchone()) or {}
    level, due, reviews = grade_card(old, grade)
    topic = ctx.conn.execute("SELECT topic_id FROM steps WHERE lesson_id = ? AND idx = ?", (ctx.lesson["id"], index)).fetchone()
    ctx.conn.execute(
        "INSERT INTO srs_items (user_id, subject_id, key, title, kind, note, explain, file, page, video, box, due, reviews, source, topic_id)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(user_id, subject_id, key) DO UPDATE SET title = excluded.title, kind = excluded.kind, note = excluded.note,"
        " explain = excluded.explain, file = excluded.file, page = excluded.page, video = excluded.video, box = excluded.box,"
        " due = excluded.due, reviews = excluded.reviews",
        (ctx.uid, ctx.subj["id"], key, st["title"], st.get("kind"), st.get("note"), st.get("explain"), st.get("file"),
         st.get("page"), dumps(st.get("video") or []), level, due, dumps(reviews), old.get("source") or ctx.script["title"],
         topic[0] if topic else None))


def rate_card(ctx, key, grade):
    old = row(ctx.conn.execute("SELECT * FROM srs_items WHERE user_id = ? AND subject_id = ? AND key = ?",
                               (ctx.uid, ctx.subj["id"], key)).fetchone())
    if old:
        level, due, reviews = grade_card(old, grade)
        ctx.conn.execute("UPDATE srs_items SET box = ?, due = ?, reviews = ? WHERE id = ?", (level, due, dumps(reviews), old["id"]))


PROFILE_KEYS = {"provider": ("vezilka", "claude"), "level": ("faculty", "high", "primary")}
MODEL_RE = re.compile(r"^[A-Za-z0-9._-]{1,63}$")


def change_setting(ctx, key, value):
    if key in ("lesson_model", "chat_model", "review_model") and isinstance(value, str) and MODEL_RE.match(value):
        s = dict(ctx.u["settings"], **{key: value})
        save_user(ctx, settings=dumps(s))
    elif key == "calendar_all":
        s = dict(ctx.u["settings"], calendar_all=bool(value))
        save_user(ctx, settings=dumps(s))
    elif key in PROFILE_KEYS and value in PROFILE_KEYS[key]:
        save_user(ctx, **{key: value})
    elif key in ("consent_analytics", "terms_accepted"):
        save_user(ctx, **{key: 1 if value else 0})
    elif key == "weekly_goal_min":
        try:
            save_user(ctx, weekly_goal_min=max(0, min(100 * 60, int(value))))
        except (TypeError, ValueError):
            pass


def command(conn, user_id, cmd, jobs=None):
    """Една команда од прозорецот. Истите имиња и значења како во `StudyState::command`."""
    ctx = Ctx(conn, user_id)
    name = cmd.get("cmd") or ""

    def num(k):
        v = cmd.get(k)
        return int(v) if isinstance(v, (int, float)) or (isinstance(v, str) and v.isdigit()) else None

    if name == "subject":                                 # ново: Library → друг предмет
        s = row(conn.execute("SELECT * FROM subjects WHERE slug = ?", (cmd.get("slug") or "",)).fetchone())
        if s and s["id"] != (ctx.subj or {}).get("id"):
            kind = (ctx.u.get("activity") or {}).get("kind")
            if kind:
                set_activity(ctx, None)
            save_user(ctx, current_subject_id=s["id"])
            ctx = Ctx(conn, user_id)
            if kind in ("study", "practice"):
                set_activity(ctx, kind)
        return
    if not ctx.subj:
        return

    if name == "goto":
        if ctx.script and num("index") is not None:
            if not ctx.u.get("study_active"):
                start(ctx)
            go_to(ctx, num("index"))
    elif name == "next":
        if not ctx.u.get("study_active"):
            start(ctx)
        elif ctx.script:
            step_by(ctx, 1)
    elif name == "prev":
        if ctx.script:
            step_by(ctx, -1)
    elif name == "tick":
        i = num("index")
        if ctx.lesson and i is not None and 0 <= i < total_steps(ctx.script):
            if conn.execute("DELETE FROM progress WHERE user_id = ? AND lesson_id = ? AND step_idx = ?",
                            (user_id, ctx.lesson["id"], i)).rowcount == 0:
                conn.execute("INSERT INTO progress (user_id, lesson_id, step_idx, done_at) VALUES (?, ?, ?, ?)",
                             (user_id, ctx.lesson["id"], i, now()))
    elif name == "start":
        start(ctx)
    elif name == "stop":
        save_user(ctx, study_active=0)
    elif name == "activity":
        k = cmd.get("kind")
        set_activity(ctx, k if k in ("study", "practice") else None)
    elif name == "settings":
        change_setting(ctx, cmd.get("key") or "", cmd.get("value"))
    elif name == "archive_reopen":
        lid = num("id")
        target = conn.execute("SELECT id FROM lessons WHERE id = ? AND subject_id = ? AND status = 'archived'",
                              (lid, ctx.subj["id"])).fetchone() if lid else None
        if target:
            archive_current(ctx, False)
            conn.execute("UPDATE lessons SET status = 'active', finished_at = NULL WHERE id = ?", (lid,))
            set_status(user_id, "Лекцијата е повторно активна.")
    elif name == "archive_delete":
        lid = num("id")
        if lid:
            conn.execute("DELETE FROM lessons WHERE id = ? AND subject_id = ? AND status = 'archived'", (lid, ctx.subj["id"]))
    elif name == "set_aside":
        save_user(ctx, study_active=0)
        archive_current(ctx, False)
    elif name == "rate_step":
        if num("index") is not None:
            rate_step(ctx, num("index"), min(2, num("grade") if num("grade") is not None else 2))
    elif name == "rate_card":
        rate_card(ctx, cmd.get("key") or "", min(2, num("grade") if num("grade") is not None else 2))
    elif name == "card_delete":
        conn.execute("DELETE FROM srs_items WHERE user_id = ? AND subject_id = ? AND key = ?",
                     (user_id, ctx.subj["id"], cmd.get("key") or ""))
    elif name == "exam_past":
        f = cmd.get("file") or ""
        if conn.execute("SELECT 1 FROM materials WHERE subject_id = ? AND path = ?", (ctx.subj["id"], f)).fetchone():
            ext = unique_exam_id(conn, ctx.subj["id"])
            conn.execute("INSERT INTO tests (subject_id, ext_id, title, kind, mode, source, duration_min, max_points, tasks, created_at)"
                         " VALUES (?, ?, ?, 'past', 'written', ?, 90, 0, '[]', ?)",
                         (ctx.subj["id"], ext, Path(f).stem, f, now()))
    elif name == "exam_begin":
        t = exam_row(conn, ctx.subj["id"], cmd.get("id"))
        if t:
            a = last_attempt(conn, t["id"], user_id)
            if a and not a.get("finished_at"):
                conn.execute("UPDATE attempts SET started_at = ? WHERE id = ?", (now(), a["id"]))
            else:
                conn.execute("INSERT INTO attempts (test_id, user_id, started_at, max_points) VALUES (?, ?, ?, ?)",
                             (t["id"], user_id, now(), t["max_points"]))
            set_activity(ctx, None)
            set_activity(ctx, "exam", exam=t["ext_id"])
    elif name == "exam_submit":
        t = exam_row(conn, ctx.subj["id"], cmd.get("id"))
        a = last_attempt(conn, t["id"], user_id) if t else None
        if a and not a.get("finished_at"):
            spent = (now() - a["started_at"]) // 60 if a.get("started_at") else None
            conn.execute("UPDATE attempts SET finished_at = ?, spent_min = ? WHERE id = ?", (now(), spent, a["id"]))
            act = ctx.u.get("activity") or {}
            if act.get("kind") == "exam" and act.get("exam") == t["ext_id"]:
                set_activity(ctx, None)
            set_status(user_id, "Предадено. Ривјуто со модел доаѓа во следниот дел.")
    elif name == "exam_delete":
        t = exam_row(conn, ctx.subj["id"], cmd.get("id"))
        if t:
            act = ctx.u.get("activity") or {}
            if act.get("kind") == "exam" and act.get("exam") == t["ext_id"]:
                set_activity(ctx, None)
            conn.execute("DELETE FROM tests WHERE id = ?", (t["id"],))
    elif name in ("chat_clear",):
        conn.execute("DELETE FROM chats WHERE user_id = ? AND subject_id = ?", (user_id, ctx.subj["id"]))
        conn.execute("DELETE FROM subject_state WHERE user_id = ? AND subject_id = ?", (user_id, ctx.subj["id"]))
    elif name in ("ask", "quick"):
        if jobs:
            jobs.ask(ctx, cmd)
    elif name == "job_stop":
        if jobs:
            jobs.stop(user_id)
    elif name in ("lesson", "toc", "exam_mock", "exam_review", "exam_key", "job_continue"):
        set_status(user_id, "Генерирањето со модел (лекции, колоквиуми, ривју, клуч) доаѓа во следниот дел.")
    # page, open: ги отвора прелистувачот сам (companion.html); exams_refresh: нема што.


def unique_exam_id(conn, sid):
    ext = now()
    while conn.execute("SELECT 1 FROM tests WHERE subject_id = ? AND ext_id = ?", (sid, str(ext))).fetchone():
        ext += 1
    return str(ext)


def step_by(ctx, delta):
    i = ctx.cursor() + delta
    if i < 0:
        return
    if cursor_at(ctx.script, i):
        go_to(ctx, i)
    else:                                                 # крај на скриптата: во архива, па задачи
        archive_current(ctx, True)
        save_user(ctx, study_active=0)
        set_activity(ctx, "practice")
        set_status(ctx.uid, "Лекцијата е завршена ✓ Следната скрипта со модел доаѓа во следниот дел.")


def chat_context(ctx, with_step=True):
    """Каде е ученикот, за прашање до моделот (како `context()` во study_ui.rs)."""
    out = f"Предмет: {ctx.subj['title']} (папка: {ctx.subj.get('folder') or '—'})."
    if ctx.subj.get("main_file"):
        out += f" Главен извор: \"{ctx.subj['main_file']}\"."
    if with_step and ctx.script:
        st = step_at(ctx.script, ctx.cursor())
        if st:
            out += (f"\nТековен чекор: {KIND_LABEL.get(st.get('kind'), 'Чекор')} „{st['title']}“"
                    f" ({st.get('file') or ''}, стр. {st.get('page')}). Белешка: {st.get('note') or ''}")
    return out
