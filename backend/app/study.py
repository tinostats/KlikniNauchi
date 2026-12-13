"""Придружната апликација (Study) од PdfCraft, пренесена на сервер со база.

Ја прави истата состојба (`/api/state`) што ја правеше PdfCraft (`study_ui.rs` → `snapshot`) и ги извршува
истите команди (`/api/cmd` → `command`), така што оригиналниот `companion.html` работи без промени во логиката.
Наместо папката `.study/` на предметот, сè се чита и пишува во базата: оригиналите не се допираат.
"""
import json
import os
import re
import subprocess
import shutil
import time
from pathlib import Path

from . import coding, config
from .db import row, rows

BOX_DAYS = [1, 3, 7, 14, 30, 60]          # store.rs: интервали на повторување по ниво
# Пристапност (Профил → ♿): сè исклучено, апликацијата изгледа исто за сите додека некој не вклучи нешто
A11Y_DEFAULT = {"voice": "marija", "rate": 0, "colorblind": False, "easy": False, "big": False, "extratime": False, "subtitles": False}
DEFAULT_SETTINGS = {"lesson_model": "opus", "chat_model": "sonnet", "review_model": "opus", "calendar_all": False, "a11y": A11Y_DEFAULT,
                    "lang": "mk"}
# Јазик на интерфејсот и на новите лекции (Профил → 🌐). Постојните лекции остануваат на јазикот на кој се направени.
# код → (име во промптот, сопствено име, писмо). Влашки и ромски се нацрт.
LANGS = {"mk": ("македонски", "македонски", "кирилица"), "en": ("англиски", "English", "латиница"),
         "sq": ("албански", "shqip", "латиница"), "sr": ("српски", "српски", "кирилица"),
         "bs": ("босански", "bosanski", "латиница"), "tr": ("турски", "Türkçe", "латиница"),
         "rup": ("влашки (армански)", "armãneashti", "латиница"), "rom": ("ромски", "romani čhib", "латиница")}


def lang_of(u):
    l = ((u or {}).get("settings") or {}).get("lang")
    return l if l in LANGS else "mk"


def clean_a11y(v):
    out = dict(A11Y_DEFAULT)
    if not isinstance(v, dict):
        return out
    if v.get("voice") in ("marija", "aleksandar"):
        out["voice"] = v["voice"]
    try:
        out["rate"] = max(-40, min(40, int(round(float(v.get("rate", 0)) / 5)) * 5))
    except (TypeError, ValueError):
        pass
    for k in ("colorblind", "easy", "big", "extratime", "subtitles"):
        out[k] = bool(v.get(k))
    return out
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


LEVELS = ("faculty", "high", "primary", "informal")      # informal: неформална едукација, со цели наместо програма
GRADES = {"primary": range(1, 10), "high": range(1, 5)}     # основно 1–9 одд., средно I–IV год.


def clean_grade(level, grade):
    try:
        g = int(grade)
    except (TypeError, ValueError):
        return None
    return g if g in GRADES.get(level, ()) else None


ORDINALS = [("девет", 9), ("прв", 1), ("втор", 2), ("трет", 3), ("четврт", 4), ("пет", 5), ("шест", 6), ("седм", 7), ("осм", 8)]


def grade_from_title(title):
    """„Македонски јазик · 7 одделение“ или „… за трето одделение“ → 7 / 3 (само за основно; „II година“ може да е и факултет)."""
    t = str(title or "").lower()
    m = re.search(r"(?<!\d)([1-9])\s*[-.]?\s*(?:одд|одделени)", t)
    if m:
        return int(m.group(1))
    m = re.search(r"(?<![а-ш])([а-ш]+)\s+одд", t)
    return next((g for w, g in ORDINALS if m and m.group(1).startswith(w)), None)


def register_of(conn, user_id, sid):
    r = conn.execute("SELECT register FROM subject_state WHERE user_id = ? AND subject_id = ?", (user_id, sid)).fetchone()
    return max(-1, min(1, int(r[0] or 0))) if r else 0


def audience(conn, u, subj):
    """За кого се лекциите: ниво и одделение на предметот + јазикот што го избрал ученикот за тој предмет."""
    level = subj.get("level") if subj.get("level") in LEVELS else (u.get("level") if u.get("level") in LEVELS else "faculty")
    return {"level": level, "grade": clean_grade(level, subj.get("grade")), "register": register_of(conn, u["id"], subj["id"]),
            "program": bool(subj.get("program")), "program_school": bool(school_program(conn, subj)), "lang": lang_of(u),
            "goals": goals(conn, subj) if level == "informal" else []}


GOAL_KEYS = ("id", "institution", "faculty", "title", "academic_year", "conditions", "knowledge", "details", "application_end", "source_url")


def goals(conn, subj):
    """Целите на предметот (неформална едукација): избраните објави, во редоследот како се додадени."""
    try:
        ids = [int(i) for i in json.loads(subj.get("goals") or "[]")]
    except (TypeError, ValueError):
        return []
    by = {r["id"]: r for r in rows(conn.execute(f"SELECT {', '.join(GOAL_KEYS)} FROM announcements WHERE id IN ({', '.join('?' * len(ids))})", ids))}
    return [by[i] for i in ids if i in by]


def set_audience(conn, user_id, subj, cmd):
    level = cmd.get("level") if cmd.get("level") in LEVELS else subj.get("level")
    if "level" in cmd or "grade" in cmd:
        grade = clean_grade(level, cmd.get("grade") if "grade" in cmd else subj.get("grade"))
        conn.execute("UPDATE subjects SET level = ?, grade = ? WHERE id = ?", (level, grade, subj["id"]))
    if "register" in cmd:
        try:
            reg = max(-1, min(1, int(cmd.get("register"))))
        except (TypeError, ValueError):
            reg = 0
        conn.execute("INSERT INTO subject_state (user_id, subject_id, register) VALUES (?, ?, ?)"
                     " ON CONFLICT(user_id, subject_id) DO UPDATE SET register = excluded.register", (user_id, subj["id"], reg))


def current_subject(conn, u):
    s = None
    if u.get("current_subject_id"):
        s = row(conn.execute("SELECT * FROM subjects WHERE id = ? AND owner_id = ?", (u["current_subject_id"], u["id"])).fetchone())
    if not s:
        s = row(conn.execute("SELECT * FROM subjects WHERE owner_id = ? ORDER BY id LIMIT 1", (u["id"],)).fetchone())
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
            "SELECT idx, part, title, kind, file, page, note, explain, links, module, code, video, exam, standard FROM steps"
            " WHERE lesson_id = ? ORDER BY idx", (lesson["id"],))):
        part = st.pop("part")
        st.pop("idx")
        st["rects"] = []
        while part >= len(out):
            out.append({"title": "", "background": [], "steps": []})
        out[part]["steps"].append(st)
    return {"title": lesson["title"], "background": lesson.get("background") or [],
            "exam_summary": lesson.get("exam_summary") or [], "lessons": out, "lang": lesson.get("lang") or "mk"}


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


def topic_for(conn, sid, file, page):
    """Најдлабоката тема од содржината што ја содржи (file, page)."""
    if not file or not page:
        return None
    r = conn.execute("SELECT id FROM topics WHERE subject_id = ? AND file = ? AND page IS NOT NULL AND page <= ?"
                     " AND (page_end IS NULL OR page_end >= ?) ORDER BY level DESC, page DESC LIMIT 1",
                     (sid, file, page, page)).fetchone()
    return r[0] if r else None


def update_topic_exam_counts(conn, sid):
    conn.execute("UPDATE topics SET exam_count = COALESCE((SELECT SUM(COALESCE(json_extract(s.exam, '$.count'), 0)) FROM steps s"
                 " JOIN lessons l ON l.id = s.lesson_id WHERE s.topic_id = topics.id), 0) WHERE subject_id = ?", (sid,))


def replace_topics(conn, sid, file, entries):
    """Нова содржина на документот (од Claude/VEZILKA): [{title, page, level}]."""
    entries = [e for e in entries if isinstance(e, dict) and e.get("title")]
    for table in ("steps", "mistakes", "srs_items"):
        conn.execute(f"UPDATE {table} SET topic_id = NULL WHERE topic_id IN (SELECT id FROM topics WHERE subject_id = ? AND file = ?)", (sid, file))
    conn.execute("DELETE FROM topics WHERE subject_id = ? AND file = ?", (sid, file))
    base = conn.execute("SELECT COALESCE(MAX(ord), -1) + 1 FROM topics WHERE subject_id = ?", (sid,)).fetchone()[0]
    for i, e in enumerate(entries):
        lvl = int(e.get("level") or 0)
        page = int(e["page"]) if str(e.get("page") or "").isdigit() else None
        end = None
        for nxt in entries[i + 1:]:
            if int(nxt.get("level") or 0) <= lvl and str(nxt.get("page") or "").isdigit():
                end = max(int(nxt["page"]) - 1, page or 0)
                break
        conn.execute("INSERT INTO topics (subject_id, file, title, page, page_end, level, ord) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (sid, file, str(e["title"]), page, end, lvl, base + i))
    for st_id, f, pg in conn.execute("SELECT s.id, s.file, s.page FROM steps s JOIN lessons l ON l.id = s.lesson_id"
                                     " WHERE l.subject_id = ? AND s.file = ?", (sid, file)).fetchall():
        conn.execute("UPDATE steps SET topic_id = ? WHERE id = ?", (topic_for(conn, sid, f, pg), st_id))
    if not conn.execute("SELECT main_file FROM subjects WHERE id = ?", (sid,)).fetchone()[0]:
        conn.execute("UPDATE subjects SET main_file = ? WHERE id = ?", (file, sid))
    update_topic_exam_counts(conn, sid)


# ─────────────────────────────────────────────────────────────── состојба (snapshot)

def snapshot(conn, user_id, job=None):
    u = user(conn, user_id)
    subj = current_subject(conn, u)
    if not subj:
        return {"v": 1, "web": True, "now": now(), "tz": local_tz(), "subjects": [], "user": public_user(u),
                "settings": u["settings"], "vezilka": bool(config.VEZILKA_BASE_URL and config.VEZILKA_API_KEY)}
    sid = subj["id"]
    settings = u["settings"]
    lesson = active_lesson(conn, sid)
    script = load_script(conn, lesson) if lesson else None
    rates = answer_rates(conn, lesson) if lesson else {}
    for i, st in enumerate(st for l in (script or {}).get("lessons", []) for st in l["steps"]):
        if st["code"]:
            st["code"] = dict(coding.public(st["code"]), rate=rates.get((i, "")))
    counts, first = answer_counts(conn, lesson) if lesson else {}, 0
    for l in (script or {}).get("lessons", []):
        end = first + len(l["steps"])
        l["mistakes"] = mistake_pct(c for (i, _), c in counts.items() if first <= i < end)
        first = end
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
        "subject": dict({"slug": subj["slug"], "title": subj["title"], "source": subj["source"], "toc_mode": subj.get("toc_mode")},
                        **audience(conn, u, subj)),
        "program": program_view(conn, user_id, subj),
        "programSchool": program_view(conn, user_id, subj, school_program(conn, subj) or {}, None) or None,
        "programs": [{"path": m["path"], "role": m["role"], "read": bool(m["data"]), "title": Path(m["path"]).stem}
                     for m in programs(conn, subj)],
        "file": os.path.basename(file) if file else "",
        "filePath": file or main,
        "mainFile": main,
        "page": (cur_step or {}).get("page") or 1,
        "pages": None,
        "hud": True,
        "active": bool(u.get("study_active")),
        "cursor": cursor,
        "script": script,
        "lesson": dict(store_info(conn, lesson), id=lesson["id"]) if lesson else None,
        "done": done,
        "toc": [[r[0], r[1], r[2]] for r in conn.execute(
            "SELECT title, level, page FROM topics WHERE subject_id = ? AND file = ? AND page IS NOT NULL ORDER BY ord",
            (sid, main))],
        "chat": [[bool(r[0]), r[1]] for r in conn.execute(
            "SELECT me, text FROM chats WHERE user_id = ? AND subject_id = ? ORDER BY id", (user_id, sid))],
        "job": job,
        "paused": paused_kind(user_id, sid),
        "status": get_status(user_id),
        "activity": {"kind": act["kind"], "start": act["start"], "tz": act.get("tz", local_tz())} if act else None,
        "now": t,
        "tz": local_tz(),
        "log": log,
        "history": history(conn, user_id, sid),
        "lectures": [{"lecture": r[0], "title": r[1], "file": r[2], "duration": r[3], "source": r[4],
                      "transcript": f".study/transcripts/{r[0]}.txt", "has_tr": bool(r[5])} for r in conn.execute(
            "SELECT num, title, file, duration, source_url, instr(transcript, '] ') > 0 FROM lectures WHERE subject_id = ? ORDER BY num",
            (sid,))],
        "asr": _asr_status(sid),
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


def paused_kind(user_id, sid):
    from .providers import JOBS
    return JOBS.paused_kind(user_id, sid)


def log_entry(r):
    data = r.get("data") or {}
    return {"start": r["start_at"], "end": r["end_at"], "tz": r.get("tz") or 3600, "kind": r["kind"],
            "folder": "", "lesson": r.get("label") or "", "review": data.get("review") if isinstance(data, dict) else None}


def public_user(u):
    return {k: u.get(k) for k in ("id", "name", "level", "provider", "consent_analytics", "terms_accepted", "weekly_goal_min")}


def store_info(conn, lesson):
    """Дали своја лекција е објавена во Store; за земена од друг: името на авторот."""
    a = conn.execute("SELECT name FROM users WHERE id = ?", (lesson["author_id"],)).fetchone()
    return {"published": bool(lesson["store"]), "author": a[0] if a else None}


def history(conn, user_id, sid):
    out = []
    for l in rows(conn.execute(
            "SELECT id, title, parts, total_steps, complete, finished_at, store, author_id FROM lessons WHERE subject_id = ? AND status = 'archived'"
            " ORDER BY COALESCE(finished_at, 0), id", (sid,))):
        done = conn.execute("SELECT COUNT(*) FROM progress WHERE user_id = ? AND lesson_id = ?", (user_id, l["id"])).fetchone()[0]
        out.append({"finished": l["finished_at"] or 0, "title": l["title"], "lessons": [p.get("title", "") for p in l["parts"] or []],
                    "archive": str(l["id"]), "complete": bool(l["complete"]), "done": done, "total": l["total_steps"],
                    **store_info(conn, l)})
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
    for s in rows(conn.execute("SELECT id, slug, title, level, grade, source, store, from_subject_id FROM subjects WHERE owner_id = ? ORDER BY id", (user_id,))):
        sid = s.pop("id")
        al = conn.execute("SELECT id, title, total_steps FROM lessons WHERE subject_id = ? AND status = 'active'"
                          " ORDER BY created_at DESC LIMIT 1", (sid,)).fetchone()
        s.update({
            "current": sid == current_id,
            "published": bool(s.pop("store")),
            "copied": bool(s.pop("from_subject_id")),      # земен од Store: не се објавува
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
    return {"id": t["ext_id"], "title": t["title"], "kind": t["kind"], "mode": t.get("mode") or "written", "source": t["source"],
            "duration_min": t["duration_min"] or 90, "max_points": t["max_points"] or 0, "tasks": t["tasks"] or [],
            "started": (a or {}).get("started_at"), "submitted": (a or {}).get("finished_at"),
            "spent_min": (a or {}).get("spent_min")}


def list_exams(conn, user_id, subj):
    out = []
    for t in rows(conn.execute("SELECT * FROM tests WHERE subject_id = ?", (subj["id"],))):
        a = last_attempt(conn, t["id"], user_id)
        rev = (a or {}).get("review") or None
        out.append({"id": t["ext_id"], "title": t["title"], "kind": t["kind"], "mode": t.get("mode") or "written", "source": t["source"],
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
            "answers": answer_names(subj, ext_id, a), "oral": (a or {}).get("answers") or []}


def oral_dir(subj, ext_id):
    return upload_dir(subj, ext_id) / "oral"


def save_oral_answer(conn, user_id, ext_id, n, transcript=None, audio=None):
    """Усен одговор на прашање n: текстот (од ASR или поправен рачно) и името на снимката. → True ако е зачувано."""
    subj = current_subject(conn, user(conn, user_id))
    t = exam_row(conn, subj["id"], ext_id) if subj else None
    a = last_attempt(conn, t["id"], user_id) if t else None
    if not a or not a.get("started_at") or a.get("finished_at"):
        return False
    answers = [x for x in (a.get("answers") or []) if isinstance(x, dict)]
    entry = next((x for x in answers if str(x.get("n")) == str(n)), None)
    if entry is None:
        entry = {"n": str(n), "transcript": ""}
        answers.append(entry)
    if transcript is not None:
        entry["transcript"] = str(transcript)[:20000]
    if audio:
        entry["audio"] = (entry.get("audio") or []) + [audio]
    answers.sort(key=lambda x: (len(str(x.get("n"))), str(x.get("n"))))
    conn.execute("UPDATE attempts SET answers = ? WHERE id = ?", (dumps(answers), a["id"]))
    return True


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


AUDIO_EXT = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/mpeg": ".mp3", "audio/wav": ".wav",
             "audio/x-wav": ".wav", "video/webm": ".webm"}


def oral_upload(user_id, body, ctype, ext_id, n):
    """Снимка од микрофонот → (текст, мотор, грешка, име). Со колоквиум и прашање снимката се чува кон одговорот."""
    from . import speech
    from .db import connect
    ext = AUDIO_EXT.get((ctype or "").split(";")[0].strip().lower(), ".webm")
    name = f"{re.sub(r'[^0-9A-Za-z]', '', str(n or ''))[:8] or 'x'}-{int(time.time() * 1000)}{ext}"
    conn = connect()
    try:
        subj = current_subject(conn, user(conn, user_id))
        if ext_id and subj and exam_row(conn, subj["id"], ext_id):
            d = oral_dir(subj, ext_id)
        else:
            d, ext_id = config.DATA_DIR / "tmp", ""
        d.mkdir(parents=True, exist_ok=True)
        path = d / name
        path.write_bytes(body)
        prompt = None
        if ext_id and n:
            t = exam_row(conn, subj["id"], ext_id)
            task = next((x for x in (t.get("tasks") or []) if isinstance(x, dict) and str(x.get("n")) == str(n)), None)
            if task:
                prompt = speech.asr_prompt(task.get("text") or "", subj.get("title") or "")
        text, engine, err = speech.transcribe(path, prompt)
        if ext_id and n and not err:
            save_oral_answer(conn, user_id, ext_id, n, audio=name)
            conn.commit()
        if not ext_id:
            path.unlink(missing_ok=True)
    finally:
        conn.close()
    return text, engine, err, name


# ─────────────────────────────────────────────────────────────── нов предмет (Library → „+ Додај предмет“)

TRANSLIT = dict(zip("абвгдѓежзѕијклљмнњопрстќуфхцчџш",
                    ["a", "b", "v", "g", "d", "gj", "e", "zh", "z", "dz", "i", "j", "k", "l", "lj", "m", "n", "nj", "o", "p", "r", "s",
                     "t", "kj", "u", "f", "h", "c", "ch", "dzh", "sh"]))
MATERIAL_EXT = {".pdf": "literature", ".djvu": "literature", ".epub": "literature", ".docx": "literature", ".txt": "literature",
                ".pptx": "slides", ".ppt": "slides", ".webm": "recording", ".mp4": "recording", ".mkv": "recording",
                ".mp3": "recording", ".m4a": "recording", ".jpg": "other", ".jpeg": "other", ".png": "other"}
TEST_WORDS = ("тест", "test", "kol", "колоквиум", "испит", "ispit", "рок", "тромесеч", "полугод")


OWN = "@own/"     # материјали што корисникот ги додал во предмет со оригинална папка: стојат во data/added/<slug>/


def own_dir(subj):
    return config.DATA_DIR / "added" / subj["slug"]


def is_own_folder(subj):
    """Предмет направен во апликацијата (папката е во data/subjects) — таму смее да се пишува директно."""
    try:
        return (config.DATA_DIR / "subjects").resolve() in Path(subj["folder"] or "/").resolve().parents
    except OSError:
        return False


def abs_path(subj, rel):
    """Релативна патека од базата → фајл на дискот (папката на предметот или data/added/<slug>)."""
    rel = rel or ""
    if rel.startswith(OWN):
        return own_dir(subj) / rel[len(OWN):]
    return Path(subj["folder"] or ".") / rel


def safe_abs(subj, rel):
    """Како abs_path, но само ако навистина е во дозволената папка и постои."""
    base = (own_dir(subj) if (rel or "").startswith(OWN) else Path(subj["folder"] or ".")).resolve()
    p = abs_path(subj, rel).resolve()
    return p if base in p.parents and p.is_file() else None


def slugify(title):
    t = "".join(TRANSLIT.get(c, c) for c in (title or "").lower())
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60] or "predmet"


def create_subject(conn, user_id, title, level=None, grade=None):
    """Празен предмет со своја папка во data/subjects/<slug>; станува отворен предмет. → slug"""
    title = re.sub(r"\s+", " ", str(title or "")).strip()[:120]
    if not title:
        return None
    u = user(conn, user_id)
    base = slugify(title)
    slug, i = base, 2
    while conn.execute("SELECT 1 FROM subjects WHERE slug = ?", (slug,)).fetchone():
        slug, i = f"{base}-{i}", i + 1
    folder = config.DATA_DIR / "subjects" / slug
    folder.mkdir(parents=True, exist_ok=True)
    level = level if level in LEVELS else (u.get("level") if u.get("level") in LEVELS else "faculty")
    grade = clean_grade(level, grade) or clean_grade(level, grade_from_title(title))
    cur = conn.execute("INSERT INTO subjects (slug, title, level, grade, source, owner_id, folder, created_at) VALUES (?, ?, ?, ?, 'user', ?, ?, ?)",
                       (slug, title, level, grade, user_id, str(folder), now()))
    ctx = Ctx(conn, user_id)
    if (ctx.u.get("activity") or {}).get("kind"):
        set_activity(ctx, None)
    conn.execute("UPDATE users SET current_subject_id = ? WHERE id = ?", (cur.lastrowid, user_id))
    return slug


# ─────────────────────────────────────────────────────────────── наставна програма (БРО) / силабус

STD_ID = re.compile(r"Ш?\d+\.\d+\.\d+")      # „1.4.2“ од официјалната, „Ш1.4.2“ од школската програма


def programs(conn, subj):
    """Програмите на предметот: [{path, role, data}], официјалната прва. Првата додадена е официјална ако ниедна не е означена."""
    ms = rows(conn.execute("SELECT id, path, role, data FROM materials WHERE subject_id = ? AND kind = 'program' ORDER BY id", (subj["id"],)))
    if ms and not any(m["role"] == "official" for m in ms):
        ms[0]["role"] = "official"
        conn.execute("UPDATE materials SET role = 'official' WHERE id = ?", (ms[0]["id"],))
    for m in ms:
        m["role"] = m["role"] or "school"
        if m["role"] == "official" and not m["data"] and subj.get("program"):     # прочитана пред да имаше повеќе програми
            m["data"] = subj["program"]
    return sorted(ms, key=lambda m: m["role"] != "official")


def program_file(conn, sid):
    r = conn.execute("SELECT path FROM materials WHERE subject_id = ? AND kind = 'program' ORDER BY role != 'official', id LIMIT 1", (sid,)).fetchone()
    return r[0] if r else None


def school_program(conn, subj):
    """Школската (дополнителна) програма, прочитана, со id-а „Ш1.2.3“; последната ако се повеќе."""
    for m in reversed(programs(conn, subj)):
        if m["role"] == "school" and m["data"]:
            return with_prefix(m["data"], "Ш")
    return None


def with_prefix(prog, pre):
    out = json.loads(json.dumps(prog))
    for a in out.get("areas") or []:
        a["id"] = pre + a["id"]
        for c in a.get("contents") or []:
            c["id"] = pre + c["id"]
            for st in c.get("standards") or []:
                st["id"] = pre + st["id"]
    return out


def set_program_role(conn, subj, path, role):
    """Литература → програмата е официјална или школска; официјалната е само една и нејзината содржина е во subjects.program."""
    ms = programs(conn, subj)
    if role not in ("official", "school") or not any(m["path"] == path for m in ms):
        return
    for m in ms:
        if m["role"] == "official" and m["data"] and not conn.execute("SELECT data FROM materials WHERE id = ?", (m["id"],)).fetchone()[0]:
            conn.execute("UPDATE materials SET data = ? WHERE id = ?", (dumps(m["data"]), m["id"]))
        new = role if m["path"] == path else ("school" if role == "official" else m["role"])
        conn.execute("UPDATE materials SET role = ? WHERE id = ?", (new, m["id"]))
    off = conn.execute("SELECT data FROM materials WHERE subject_id = ? AND kind = 'program' AND role = 'official' ORDER BY id LIMIT 1",
                       (subj["id"],)).fetchone()
    conn.execute("UPDATE subjects SET program = ? WHERE id = ?", (off[0] if off else None, subj["id"]))


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def normalize_program(data, file):
    """program.json од моделот → подрачја/содржини/стандарди со наши id-а („1.4.2“). None ако нема ниту еден стандард."""
    if not isinstance(data, dict) or not isinstance(data.get("areas"), list):
        return None
    strs = lambda xs, n, m=400: [str(x.get("text") if isinstance(x, dict) else x).strip()[:m] for x in (xs or [])[:n]
                                 if str(x.get("text") if isinstance(x, dict) else x).strip()]
    areas = []
    for a in [x for x in data["areas"] if isinstance(x, dict)]:
        aid = str(len(areas) + 1)
        contents = []
        for c in [x for x in (a.get("contents") or []) if isinstance(x, dict)]:
            cid = f"{aid}.{len(contents) + 1}"
            contents.append({"id": cid, "title": str(c.get("title") or "").strip()[:200], "page": _int(c.get("page")),
                             "concepts": strs(c.get("concepts"), 30, 120),
                             "standards": [{"id": f"{cid}.{i + 1}", "text": t} for i, t in enumerate(strs(c.get("standards"), 60))]})
        areas.append({"id": aid, "title": str(a.get("title") or f"Подрачје {aid}").strip()[:200], "hours": _int(a.get("hours")),
                      "outcomes": strs(a.get("outcomes"), 20), "activities": strs(a.get("activities"), 8, 300), "contents": contents})
    if not any(c["standards"] for a in areas for c in a["contents"]):
        return None
    return {"title": str(data.get("title") or "Наставна програма").strip()[:200], "issuer": str(data.get("issuer") or "").strip()[:120],
            "year": _int(data.get("year")), "hours": _int(data.get("hours")), "file": file, "areas": areas}


def program_view(conn, user_id, subj, prog=None, pfile=None):
    """Програмата за прозорецот: секој стандард со тоа колку е опфатен во лекциите, совладан и проверен на тест."""
    if prog is None:
        prog, pfile = subj.get("program"), program_file(conn, subj["id"])
    if not prog:
        return {"file": pfile, "areas": None} if pfile else None
    active = active_lesson(conn, subj["id"])
    cov = {}
    for lid, idx, std, done in conn.execute(
            "SELECT s.lesson_id, s.idx, s.standard, p.step_idx IS NOT NULL FROM steps s JOIN lessons l ON l.id = s.lesson_id"
            " LEFT JOIN progress p ON p.lesson_id = s.lesson_id AND p.step_idx = s.idx AND p.user_id = ?"
            " WHERE l.subject_id = ? AND s.standard IS NOT NULL AND s.standard != ''", (user_id, subj["id"])):
        for sid_ in STD_ID.findall(std):
            c = cov.setdefault(sid_, {"steps": 0, "done": 0, "goto": None})
            c["steps"] += 1
            c["done"] += 1 if done else 0
            if active and lid == active["id"] and c["goto"] is None:
                c["goto"] = idx
    tested = {}
    for (rev,) in conn.execute("SELECT a.review FROM attempts a JOIN tests t ON t.id = a.test_id WHERE t.subject_id = ? AND a.user_id = ?"
                               " AND a.review IS NOT NULL ORDER BY a.id", (subj["id"], user_id)):
        try:
            items = (json.loads(rev) if isinstance(rev, str) else rev or {}).get("standards") or []
        except ValueError:
            items = []
        for x in items:
            if isinstance(x, dict) and STD_ID.fullmatch(str(x.get("id") or "")):
                tested[str(x["id"])] = bool(x.get("met"))
    out = json.loads(json.dumps(prog))
    total = covered = mastered = 0
    for a in out["areas"]:
        for c in a["contents"]:
            for st in c["standards"]:
                st.update(cov.get(st["id"], {"steps": 0, "done": 0, "goto": None}), tested=tested.get(st["id"]))
                total += 1
                covered += 1 if st["steps"] else 0
                mastered += 1 if st["done"] or st["tested"] else 0
    out.update(file=pfile or prog.get("file"), total=total, covered=covered, mastered=mastered)
    return out


def material_name(name):
    base = os.path.basename(str(name or "")).strip().lstrip(".")
    base = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", "_", base)[:150]
    return base or f"fajl-{int(time.time())}"


UPLOAD_KINDS = {   # вид → (подпапка, дозволени екстензии) — како посебните папки во PdfCraft
    "literature": ("Литература", {".pdf", ".djvu", ".epub", ".docx", ".txt", ".pptx", ".ppt", ".jpg", ".jpeg", ".png"}),
    "test": ("Тестови", {".pdf", ".jpg", ".jpeg", ".png", ".docx", ".txt"}),
    "recording": ("Предавања", {".webm", ".mp4", ".mkv", ".mp3", ".m4a", ".wav", ".ogg"}),
    "program": ("Програма", {".pdf", ".docx", ".txt"}),     # наставна програма (БРО) / силабус: рамката на предметот
}


def media_duration(path):
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=60).stdout.strip()
        return int(float(out)) if out else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def add_material(conn, slug, name, write, kind=None):
    """Фајл во папката на предметот (само за предмети направени во апликацијата). write(path) го запишува.
    kind: literature | test | recording → оди во своја подпапка; без kind се погодува од името.
    → (релативна патека, вид) или None."""
    s = row(conn.execute("SELECT * FROM subjects WHERE slug = ?", (slug,)).fetchone())
    if not s or s["source"] != "user" or not s["folder"]:
        return None
    own = is_own_folder(s)                 # оригиналните папки (увезени предмети) не се менуваат: таму оди во data/added
    name = material_name(name)
    ext = Path(name).suffix.lower()
    if kind in UPLOAD_KINDS:
        sub, allowed = UPLOAD_KINDS[kind]
        if ext not in allowed:
            return None
        if kind == "literature" and ext in (".pptx", ".ppt"):
            kind = "slides"
    else:
        kind = MATERIAL_EXT.get(ext)
        if not kind:
            return None
        if any(w in name.lower() for w in TEST_WORDS) and kind in ("literature", "other"):
            kind = "test"
        sub = {"test": "Тестови", "recording": "Предавања"}.get(kind, "Литература")
    folder = (Path(s["folder"]) if own else own_dir(s)) / sub
    folder.mkdir(parents=True, exist_ok=True)
    target, i = folder / name, 2
    while target.exists():
        target, i = folder / f"{Path(name).stem} ({i}){ext}", i + 1
    write(target)
    rel = ("" if own else OWN) + f"{sub}/{target.name}"
    conn.execute("INSERT OR IGNORE INTO materials (subject_id, kind, path, title, public) VALUES (?, ?, ?, ?, 1)",
                 (s["id"], kind, rel, Path(rel).stem))
    if kind == "program":
        first = not conn.execute("SELECT 1 FROM materials WHERE subject_id = ? AND kind = 'program' AND path != ?", (s["id"], rel)).fetchone()
        conn.execute("UPDATE materials SET role = ? WHERE subject_id = ? AND path = ?", ("official" if first else "school", s["id"], rel))
    if kind == "literature" and ext == ".pdf" and not s["main_file"]:
        conn.execute("UPDATE subjects SET main_file = ? WHERE id = ?", (rel, s["id"]))
    if kind == "recording":          # во „Предавања“, по ред на прикачување
        n = conn.execute("SELECT COUNT(*) FROM lectures WHERE subject_id = ?", (s["id"],)).fetchone()[0] + 1
        conn.execute("INSERT OR IGNORE INTO lectures (subject_id, num, title, file, duration) VALUES (?, ?, ?, ?, ?)",
                     (s["id"], f"{n:02d}", Path(name).stem.replace("_", " "), rel, media_duration(target)))
    return rel, kind


# ─────────────────────────────────────────────────────────────── датотеки за прегледувачот

def material_path(conn, user_id, rel):
    """PDF/материјал по релативна патека, само ако е во материјалите на предметот и смее да се отвори."""
    subj = current_subject(conn, user(conn, user_id))
    if not subj or not rel:
        return None
    m = conn.execute("SELECT public FROM materials WHERE subject_id = ? AND path = ?", (subj["id"], rel)).fetchone()
    if not m or (subj["source"] != "user" and not m[0]):
        return None
    return safe_abs(subj, rel)


def material_page_png(conn, user_id, rel, page, width=1000):
    """Една страница од PDF како слика (▶ Час ја покажува додека гласот го чита чекорот). Кеш во data/cache/pages."""
    p = material_path(conn, user_id, rel)
    if not p or p.suffix.lower() != ".pdf" or not shutil.which("pdftoppm"):
        return None
    page, width = max(1, int(page or 1)), max(300, min(1600, int(width or 1000)))
    st = p.stat()
    import hashlib
    key = hashlib.sha1(f"{p}|{st.st_mtime_ns}|{st.st_size}|{page}|{width}".encode()).hexdigest()
    cache = config.DATA_DIR / "cache" / "pages"
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / (key + ".png")
    if not out.exists():
        try:
            subprocess.run(["pdftoppm", "-png", "-f", str(page), "-l", str(page), "-scale-to-x", str(width), "-scale-to-y", "-1",
                            "-singlefile", str(p), str(cache / key)], capture_output=True, timeout=40)
        except (OSError, subprocess.SubprocessError):
            return None
    return out.read_bytes() if out.exists() and out.stat().st_size else None


def materials_list(conn, user_id):
    """Литература на отворениот предмет: сите материјали со вид, дали е јавна, дали е избрана за содржина."""
    subj = current_subject(conn, user(conn, user_id))
    if not subj:
        return None
    tocs = dict(conn.execute("SELECT file, COUNT(*) FROM topics WHERE subject_id = ? GROUP BY file", (subj["id"],)).fetchall())
    app_folder = is_own_folder(subj)
    used = dict(conn.execute("SELECT s.file, COUNT(*) FROM steps s JOIN lessons l ON l.id = s.lesson_id WHERE l.subject_id = ?"
                             " AND s.file IS NOT NULL GROUP BY s.file", (subj["id"],)).fetchall())
    out = []
    for m in rows(conn.execute("SELECT id, kind, path, title, public FROM materials WHERE subject_id = ?"
                               " ORDER BY kind != 'program', kind, path",
                               (subj["id"],))):
        f = abs_path(subj, m["path"])
        try:
            size = f.stat().st_size if f.is_file() else None
        except OSError:
            size = None
        out.append({"path": m["path"], "title": m["title"] or Path(m["path"]).stem, "kind": m["kind"], "public": bool(m["public"]),
                    "main": m["path"] == subj.get("main_file"), "toc": tocs.get(m["path"], 0), "steps": used.get(m["path"], 0),
                    "size": size, "own": m["path"].startswith(OWN), "inapp": m["path"].startswith(OWN) or app_folder,
                    "folder": str(Path(m["path"].removeprefix(OWN)).parent) if "/" in m["path"].removeprefix(OWN) else "",
                    "ext": Path(m["path"]).suffix.lower().lstrip(".")})
    return {"subject": subj["title"], "slug": subj["slug"], "main": subj.get("main_file"), "owner": subj.get("source") == "user",
            "items": out}


def rename_material(conn, user_id, rel, new_name):
    """Литература → ✎: ново име на фајлот на дискот и во сите патеки во базата (лекции, содржина, картички, тестови).
    Само за материјали што ги додала апликацијата; оригиналните папки не се менуваат. → нова патека или None."""
    subj = current_subject(conn, user(conn, user_id))
    rel = str(rel or "")
    if not subj or not conn.execute("SELECT 1 FROM materials WHERE subject_id = ? AND path = ?", (subj["id"], rel)).fetchone():
        return None
    if not (rel.startswith(OWN) or is_own_folder(subj)):
        return None
    src = safe_abs(subj, rel)
    ext = Path(rel).suffix
    base = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", material_name(new_name)).strip() if new_name else ""
    if not src or not base:
        return None
    new_rel = (rel.rsplit("/", 1)[0] + "/" if "/" in rel else "") + base + ext
    if new_rel == rel:
        return rel
    dst = src.with_name(base + ext)
    if dst.exists() or conn.execute("SELECT 1 FROM materials WHERE subject_id = ? AND path = ?", (subj["id"], new_rel)).fetchone():
        return None
    src.rename(dst)
    try:
        sid = subj["id"]
        lessons = "SELECT id FROM lessons WHERE subject_id = ?"
        conn.execute("UPDATE materials SET path = ? WHERE subject_id = ? AND path = ?", (new_rel, sid, rel))
        conn.execute("UPDATE subjects SET main_file = ? WHERE id = ? AND main_file = ?", (new_rel, sid, rel))
        conn.execute("UPDATE topics SET file = ? WHERE subject_id = ? AND file = ?", (new_rel, sid, rel))
        conn.execute(f"UPDATE steps SET file = ? WHERE file = ? AND lesson_id IN ({lessons})", (new_rel, rel, sid))
        for a, b in {(json.dumps(rel, ensure_ascii=False), json.dumps(new_rel, ensure_ascii=False)), (json.dumps(rel), json.dumps(new_rel))}:
            for col in ("links", "exam"):
                conn.execute(f"UPDATE steps SET {col} = replace({col}, ?, ?) WHERE lesson_id IN ({lessons})", (a, b, sid))
        conn.execute("UPDATE srs_items SET file = ? WHERE subject_id = ? AND file = ?", (new_rel, sid, rel))
        conn.execute("UPDATE srs_items SET key = ? || substr(key, ?) WHERE subject_id = ? AND substr(key, 1, ?) = ?",
                     (new_rel + "|", len(rel) + 2, sid, len(rel) + 1, rel + "|"))
        conn.execute("UPDATE tests SET source = ? WHERE subject_id = ? AND source = ?", (new_rel, sid, rel))
        for a, b in {(json.dumps(rel, ensure_ascii=False), json.dumps(new_rel, ensure_ascii=False)), (json.dumps(rel), json.dumps(new_rel))}:
            conn.execute("UPDATE subjects SET program = replace(program, ?, ?) WHERE id = ?", (a, b, sid))
            conn.execute("UPDATE materials SET data = replace(data, ?, ?) WHERE subject_id = ? AND kind = 'program'", (a, b, sid))
        conn.execute("UPDATE lectures SET file = ? WHERE subject_id = ? AND file = ?", (new_rel, sid, rel))
    except Exception:
        dst.rename(src)
        raise
    return new_rel


def delete_material(conn, user_id, rel):
    """Литература → 🗑: материјалот се трга од предметот. Фајлот што го додала апликацијата оди во data/trash/<предмет>/
    (не се брише засекогаш); фајловите во оригиналните папки не се допираат. → патеката во корпата, "" ако фајлот остана, или None."""
    subj = current_subject(conn, user(conn, user_id))
    rel = str(rel or "")
    m = row(conn.execute("SELECT id, kind, role FROM materials WHERE subject_id = ? AND path = ?", (subj["id"], rel)).fetchone()) if subj else None
    if not m:
        return None
    moved = ""
    src = safe_abs(subj, rel) if (rel.startswith(OWN) or is_own_folder(subj)) else None
    if src:
        tdir = config.DATA_DIR / "trash" / subj["slug"] / Path(rel[len(OWN):] if rel.startswith(OWN) else rel).parent
        tdir.mkdir(parents=True, exist_ok=True)
        dst, i = tdir / src.name, 2
        while dst.exists():
            dst, i = tdir / f"{src.stem} ({i}){src.suffix}", i + 1
        shutil.move(str(src), str(dst))
        moved = str(dst)
    sid = subj["id"]
    for table in ("steps", "mistakes", "srs_items"):
        conn.execute(f"UPDATE {table} SET topic_id = NULL WHERE topic_id IN (SELECT id FROM topics WHERE subject_id = ? AND file = ?)", (sid, rel))
    conn.execute("DELETE FROM topics WHERE subject_id = ? AND file = ?", (sid, rel))
    conn.execute("DELETE FROM materials WHERE id = ?", (m["id"],))
    if subj.get("main_file") == rel:           # содржината оди на следната PDF литература, ако ја има
        nxt = conn.execute("SELECT path FROM materials WHERE subject_id = ? AND kind = 'literature' AND lower(path) LIKE '%.pdf' ORDER BY id LIMIT 1",
                           (sid,)).fetchone()
        conn.execute("UPDATE subjects SET main_file = ? WHERE id = ?", (nxt[0] if nxt else None, sid))
    if m["kind"] == "program" and (m["role"] or "official") == "official":   # следната програма станува официјална
        conn.execute("UPDATE subjects SET program = NULL WHERE id = ?", (sid,))
        rest = programs(conn, dict(subj, program=None))
        if rest:
            set_program_role(conn, dict(subj, program=None), rest[0]["path"], "official")
    return moved


def lecture_path(conn, user_id, num):
    subj = current_subject(conn, user(conn, user_id))
    r = conn.execute("SELECT file FROM lectures WHERE subject_id = ? AND num = ?", (subj["id"], num)).fetchone() if subj else None
    if not r or not r[0]:
        return None
    return safe_abs(subj, r[0])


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


# Процентот оди на елементот чиј текст е прашањето; како ::after, за модулот да не го гледа во својот текст. Квизот се прецртува, па се следи.
# shortcut: прашање што на екранот не е ист текст (KaTeX, над 300 знаци) останува без процент; ако затреба, модулот сам да го означи
RATES_JS = """
<style>[data-kn-rate]::after{content:attr(data-kn-rate);display:inline-block;margin-left:8px;padding:1px 8px;border:1px solid;border-radius:99px;font:600 11.5px/1.5 system-ui,sans-serif;opacity:.7;white-space:nowrap}</style>
<script>(() => {
  const norm = s => s.replace(/\\s+/g, " ").trim(), rates = new Map();
  for (const [q, rate] of Object.entries(RATES))
    for (const t of [q, new DOMParser().parseFromString(q, "text/html").body.textContent]) if (norm(t)) rates.set(norm(t), rate);
  const find = s => rates.get(norm(s)) || rates.get(norm(s).replace(/^(прашање )?\\d+ ?[.):] ?/i, ""));
  const own = el => [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join("");
  const mark = () => document.body.querySelectorAll("*").forEach(el => {
    const rate = find(own(el)) || (![...el.children].some(c => find(c.textContent)) && find(el.textContent));
    if (rate) el.dataset.knRate = rate; else delete el.dataset.knRate;
  });
  let wait = 0;
  new MutationObserver(() => { wait = wait || setTimeout(() => { wait = 0; mark(); }, 50); }).observe(document.body, {childList: true, subtree: true, characterData: true});
  mark();
})();</script>"""


def module_html(conn, user_id, name):
    subj = current_subject(conn, user(conn, user_id))
    r = conn.execute("SELECT html FROM modules WHERE subject_id = ? AND name = ?", (subj["id"], name)).fetchone() if subj else None
    if not r:
        return None
    lesson = active_lesson(conn, subj["id"])
    steps = {x[0] for x in conn.execute("SELECT idx FROM steps WHERE lesson_id = ? AND module = ?", (lesson["id"], name))} if lesson else set()
    rates = {q: rate for (i, q), rate in answer_rates(conn, lesson).items() if q and i in steps} if steps else {}
    return r[0] + RATES_JS.replace("RATES", json.dumps(rates).replace("<", "\\u003c")) if rates else r[0]     # прашањата ги праќа прелистувачот: без </script>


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

    def aud(self):
        return audience(self.conn, self.u, self.subj)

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
                label = (t or {}).get("title") or ("Колоквиум" if ctx.aud()["level"] == "faculty" else "Тест")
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
        from .analysis import track_step
        track_step(ctx, index)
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


def answers_lesson(conn, lesson):
    """id на лекцијата каде се бројат одговорите: за копија од Store, онаа на авторот."""
    origin = conn.execute("SELECT id FROM lessons WHERE store_id = ? AND author_id IS NULL", (lesson["store_id"],)).fetchone()
    return origin[0] if origin else lesson["id"]


def answer_counts(conn, lesson):
    """{(чекор, прашање): (точни, погрешни)} за јавна лекција: објавена, од објавен предмет или земена од Store; за приватна {}."""
    if not (lesson["store"] or lesson["author_id"]
            or conn.execute("SELECT 1 FROM subjects WHERE id = ? AND store IS NOT NULL", (lesson["subject_id"],)).fetchone()):
        return {}
    return {(i, q): (n, wrong) for i, q, n, wrong in conn.execute(
        "SELECT step_idx, question, n_right, n_wrong FROM answers WHERE lesson_id = ?", (answers_lesson(conn, lesson),))}


def answer_rates(conn, lesson):
    """{(чекор, прашање): „62% точни (од 13)“}, како `answer_counts`."""
    return {k: f"{round(100 * n / (n + wrong))}% точни (од {n + wrong})" for k, (n, wrong) in answer_counts(conn, lesson).items()}


def mistake_pct(counts):
    """Колку е тешка лекцијата: процент погрешни од сите одговори, од (точни, погрешни) по прашање; None ако никој не одговорил."""
    counts = list(counts)
    total = sum(n + wrong for n, wrong in counts)
    return round(100 * sum(wrong for _, wrong in counts) / total) if total else None


def count_answer(conn, lesson, index, question, right):
    """Уште еден точен или погрешен одговор на прашањето; одговорите во копиите од Store се бројат кај авторот."""
    lid, question, col = answers_lesson(conn, lesson), question.strip()[:300], "n_right" if right else "n_wrong"
    if conn.execute("SELECT COUNT(*) FROM answers WHERE lesson_id = ? AND step_idx = ? AND question != ?", (lid, index, question)).fetchone()[0] >= 100:
        return                                            # прашањето доаѓа од прелистувачот: да не може да се полни без крај
    conn.execute(f"INSERT INTO answers (lesson_id, step_idx, question, {col}) VALUES (?, ?, ?, 1)"
                 f" ON CONFLICT(lesson_id, step_idx, question) DO UPDATE SET {col} = {col} + 1", (lid, index, question))


PROFILE_KEYS = {"provider": ("vezilka", "claude"), "level": LEVELS}
MODEL_RE = re.compile(r"^[A-Za-z0-9._-]{1,63}$")


def change_setting(ctx, key, value):
    if key in ("lesson_model", "chat_model", "review_model") and isinstance(value, str) and MODEL_RE.match(value):
        s = dict(ctx.u["settings"], **{key: value})
        save_user(ctx, settings=dumps(s))
    elif key == "calendar_all":
        s = dict(ctx.u["settings"], calendar_all=bool(value))
        save_user(ctx, settings=dumps(s))
    elif key == "a11y" and isinstance(value, dict):         # ново: Профил → ♿ Пристапност (делумни промени)
        cur = ctx.u["settings"].get("a11y") or {}
        save_user(ctx, settings=dumps(dict(ctx.u["settings"], a11y=clean_a11y({**cur, **value}))))
    elif key == "lang" and value in LANGS:                   # Профил → 🌐 јазик
        save_user(ctx, settings=dumps(dict(ctx.u["settings"], lang=value)))
    elif key in PROFILE_KEYS and value in PROFILE_KEYS[key]:
        save_user(ctx, **{key: value})
    elif key in ("consent_analytics", "terms_accepted"):
        save_user(ctx, **{key: 1 if value else 0})
    elif key == "slots" and isinstance(value, list):        # термини за учење: [{d: 0–6 (пон=0), t: "18:00", m: мин, s: предмет}]
        clean = []
        for x in value[:40]:
            if not isinstance(x, dict) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(x.get("t") or "")):
                continue
            try:
                d, m = int(x.get("d") or 0) % 7, max(10, min(300, int(x.get("m") or 60)))
            except (TypeError, ValueError):
                continue
            slug = x.get("s") if isinstance(x.get("s"), str) and re.fullmatch(r"[\w-]{1,80}", x.get("s")) else None
            clean.append({"d": d, "t": x["t"], "m": m, "s": slug})
        clean.sort(key=lambda x: (x["d"], x["t"]))
        save_user(ctx, settings=dumps(dict(ctx.u["settings"], slots=clean)))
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
        s = row(conn.execute("SELECT * FROM subjects WHERE slug = ? AND owner_id = ?", (cmd.get("slug") or "", user_id)).fetchone())
        if s and s["id"] != (ctx.subj or {}).get("id"):
            kind = (ctx.u.get("activity") or {}).get("kind")
            if kind:
                set_activity(ctx, None)
            save_user(ctx, current_subject_id=s["id"])
            ctx = Ctx(conn, user_id)
            if kind in ("study", "practice"):
                set_activity(ctx, kind)
        return
    if name == "settings":                                # Profile важи и пред првиот предмет
        change_setting(ctx, cmd.get("key") or "", cmd.get("value"))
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
    elif name == "answer":                                # ново: одговор во квизот од модулот
        st = step_at(ctx.script, num("index")) if ctx.script and num("index") is not None else None
        if st and st["module"] and str(cmd.get("question") or "").strip() and isinstance(cmd.get("right"), bool):
            count_answer(conn, ctx.lesson, num("index"), str(cmd["question"]), cmd["right"])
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
            if t.get("mode") == "oral":
                from . import speech
                speech.warm()
    elif name == "exam_submit":
        t = exam_row(conn, ctx.subj["id"], cmd.get("id"))
        a = last_attempt(conn, t["id"], user_id) if t else None
        if a and not a.get("finished_at"):
            spent = (now() - a["started_at"]) // 60 if a.get("started_at") else None
            conn.execute("UPDATE attempts SET finished_at = ?, spent_min = ? WHERE id = ?", (now(), spent, a["id"]))
            act = ctx.u.get("activity") or {}
            if act.get("kind") == "exam" and act.get("exam") == t["ext_id"]:
                set_activity(ctx, None)
            conn.commit()
            from . import generate
            if jobs and jobs.busy(user_id):
                set_status(user_id, "Зафатен сум со друга задача; кликни „↻ Нов преглед“ кога ќе заврши.")
            elif not generate.start(ctx, {"cmd": "exam_review", "id": t["ext_id"]}):
                set_status(user_id, "Предадено.")
    elif name == "exam_oral_answer":
        save_oral_answer(conn, user_id, cmd.get("id"), cmd.get("n") or "", transcript=cmd.get("transcript") or "")
    elif name == "main_file":                             # ново: Литература → „Содржина од оваа“
        m = conn.execute("SELECT 1 FROM materials WHERE subject_id = ? AND path = ? AND kind IN ('literature', 'slides', 'other')",
                         (ctx.subj["id"], cmd.get("path") or "")).fetchone()
        if m:
            conn.execute("UPDATE subjects SET main_file = ? WHERE id = ?", (cmd["path"], ctx.subj["id"]))
    elif name == "subject_audience":                      # ново: за кого се лекциите (ниво, одделение, јазик)
        set_audience(conn, user_id, ctx.subj, cmd)
    elif name == "subject_goals":                         # неформална едукација: целите се објави (конкурс, пракса) по id
        ids = [int(i) for i in cmd.get("ids") or [] if str(i).isdigit()][:10]
        ok = {r[0] for r in conn.execute(f"SELECT id FROM announcements WHERE id IN ({', '.join('?' * len(ids))})", ids)}
        conn.execute("UPDATE subjects SET goals = ? WHERE id = ?", (json.dumps([i for i in dict.fromkeys(ids) if i in ok]), ctx.subj["id"]))
    elif name == "toc_mode":                              # ново: содржината по програмата или по литературата
        conn.execute("UPDATE subjects SET toc_mode = ? WHERE id = ?", (cmd.get("mode") if cmd.get("mode") in ("program", "lit") else None, ctx.subj["id"]))
    elif name == "material_delete":                       # ново: Литература → 🗑 (фајлот во корпа, оригиналите не се допираат)
        gone = delete_material(conn, user_id, cmd.get("path"))
        set_status(user_id, "Не можам да го избришам овој материјал." if gone is None else
                   "Избришано од предметот. Фајлот е во data/trash, ако ти треба пак." if gone else
                   "Избришано од предметот (оригиналниот фајл во папката не е допрен).")
    elif name == "program_role":                          # ново: Литература → програмата е официјална / школска
        set_program_role(conn, ctx.subj, cmd.get("path") or "", cmd.get("role"))
    elif name == "material_rename":                       # ново: Литература → ✎ преименувај
        new = rename_material(conn, user_id, cmd.get("path"), cmd.get("name"))
        set_status(user_id, f"Преименувано во „{Path(new).name}“." if new else "Не може да се преименува (името веќе постои или фајлот е во оригиналната папка).")
    elif name == "material_public":                       # ново: Литература → скриј / покажи
        conn.execute("UPDATE materials SET public = ? WHERE subject_id = ? AND path = ?",
                     (1 if cmd.get("public") else 0, ctx.subj["id"], cmd.get("path") or ""))
    elif name == "exam_delete":
        t = exam_row(conn, ctx.subj["id"], cmd.get("id"))
        if t:
            act = ctx.u.get("activity") or {}
            if act.get("kind") == "exam" and act.get("exam") == t["ext_id"]:
                set_activity(ctx, None)
            conn.execute("DELETE FROM tests WHERE id = ?", (t["id"],))
    elif name in ("chat_clear",):
        conn.execute("DELETE FROM chats WHERE user_id = ? AND subject_id = ?", (user_id, ctx.subj["id"]))
        conn.execute("UPDATE subject_state SET chat_session = NULL WHERE user_id = ? AND subject_id = ?", (user_id, ctx.subj["id"]))
    elif name == "transcribe":                            # ново: Предавања → транскрибирај (VEZILKA Whisper)
        from .lectures import TQ
        have = {r[0]: bool(r[1]) for r in conn.execute(
            "SELECT num, instr(transcript, '] ') > 0 FROM lectures WHERE subject_id = ? AND (file IS NOT NULL OR source_url LIKE '%youtu%' OR source_url LIKE '%/playback/presentation/%')"
            " ORDER BY num", (ctx.subj["id"],))}
        nums = [n for n in have if not have[n]] if cmd.get("all") else [str(x) for x in (cmd.get("lectures") or []) if str(x) in have]
        if nums:
            TQ.add(ctx.subj["id"], nums)
    elif name == "transcribe_stop":
        from .lectures import TQ
        TQ.stop(ctx.subj["id"])
    elif name == "job_stop":
        j = jobs.stop(user_id) if jobs else None
        print(f"■ Стоп: {'задача ' + j.kind if j else 'нема задача во тек'}; ги гасам процесите на моделот", flush=True)
        set_status(user_id, "Запрено. „▶ Продолжи“ продолжува од каде што застана." if j and j.session and j.kind != "chat" else "Запрено.")
    elif name in ("ask", "quick", "lesson", "toc", "program", "exam_mock", "exam_review", "exam_key", "job_continue"):
        from . import generate
        generate.start(ctx, cmd)
    # page, open: ги отвора прелистувачот сам (companion.html); exams_refresh: нема што.


def _asr_status(sid):
    from .lectures import TQ
    return TQ.status(sid)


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
        from . import generate
        from .providers import JOBS
        ctx.conn.commit()
        if JOBS.busy(ctx.uid) or not generate.start(Ctx(ctx.conn, ctx.uid), {"cmd": "lesson"}):
            set_status(ctx.uid, "Лекцијата е завршена ✓")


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
