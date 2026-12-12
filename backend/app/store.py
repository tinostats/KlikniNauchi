"""Store: корисник објавува своја лекција или цел предмет (Library), другите ги земаат како своја копија (со свој напредок).

Објавено е тоа што има `store` (име и опис за Store). Копијата го има истиот `store_id`; чија е: `lessons.author_id`, `subjects.from_subject_id`.
Со лекцијата одат модулите, предавањата и материјалите на кои се повикува; со предметот сите лекции, предавања и материјали, содржината
и програмата. Секогаш само материјалите што се 🌐 јавни во Литература: за скриените останува само „книга, стр. N“.
"""
import json
import os
import re
import secrets
import shutil
from pathlib import Path

from . import study
from .db import row, rows
from .repo import Forbidden


def _steps(script):
    return [st for l in script["lessons"] for st in l["steps"]]


def _dicts(v):
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _sources(conn, subj, script=None):
    """→ (материјали што се споделуваат, имиња на скриените, предавања што одат со лекцијата); без script: сѐ од предметот"""
    materials = rows(conn.execute("SELECT kind, path, title, citation, public, role, data FROM materials WHERE subject_id = ? ORDER BY path", (subj["id"],)))
    lectures = rows(conn.execute("SELECT num, title, file, duration, source_url, transcript FROM lectures WHERE subject_id = ?", (subj["id"],)))
    if script is None:
        files = {m["path"] for m in materials}
    else:
        files, nums = set(), set()
        for st in _steps(script):
            refs = st["exam"].get("refs") if isinstance(st["exam"], dict) else None
            files.update(str(x["file"]) for x in [st, *_dicts(st["links"]), *_dicts(refs)] if x.get("file"))
            nums.update(str(v.get("lecture")) for v in _dicts(st["video"]))
        lectures = [l for l in lectures if l["num"] in nums]
    files.update(l["file"] for l in lectures if l["file"])
    public = [m for m in materials if m["public"] and m["path"] in files and study.safe_abs(subj, m["path"])]
    paths = {m["path"] for m in public}
    return public, sorted(Path(f).name for f in files - paths), [l for l in lectures if not l["file"] or l["file"] in paths]


# табела → (колона по која се бара, колона што ја има само копијата, порака)
KINDS = {"lessons": ("id", "author_id", "Оваа лекција е земена од „Библиотека“; се објавуваат само свои лекции."),
         "subjects": ("slug", "from_subject_id", "Овој предмет е земен од „Библиотека“; се објавуваат само свои предмети.")}


def _own(conn, key, table):
    col, copied, message = KINDS[table]
    x = row(conn.execute(f"SELECT * FROM {table} WHERE {col} = ?", (key,)).fetchone())
    if x[copied]:
        raise Forbidden(message)
    return x


def _lessons(conn, sid):
    return rows(conn.execute("SELECT * FROM lessons WHERE subject_id = ? AND total_steps > 0 ORDER BY id", (sid,)))


def preview(conn, key, table="lessons"):
    """За прозорецот „Објави во Store“: име, опис, автор и што ќе се сподели. key: id на лекцијата или slug на предметот."""
    x = _own(conn, key, table)
    lesson = table == "lessons"
    subj = row(conn.execute("SELECT * FROM subjects WHERE id = ?", (x["subject_id"],)).fetchone()) if lesson else x
    public, hidden, _ = _sources(conn, subj, study.load_script(conn, x) if lesson else None)
    author = conn.execute("SELECT name FROM users WHERE id = ?", (subj["owner_id"],)).fetchone()[0]
    return {"title": x["title"], "about": "", **(x["store"] or {}), "published": bool(x["store"]), "author": author,
            "shared": [Path(m["path"]).name for m in public], "hidden": hidden,
            **({} if lesson else {"lessons": [l["title"] for l in _lessons(conn, subj["id"])]})}


def publish(conn, key, title, about, table="lessons"):
    """Ја објавува, или го менува името и описот ако е веќе објавена. → False без име"""
    x = _own(conn, key, table)
    title = re.sub(r"\s+", " ", str(title or "")).strip()[:120]
    if not title:
        return False
    info = {"title": title, "about": str(about or "").strip()[:500], "at": (x["store"] or {}).get("at") or study.now()}
    conn.execute(f"UPDATE {table} SET store_id = ?, store = ? WHERE id = ?", (x["store_id"] or secrets.token_hex(8), study.dumps(info), x["id"]))
    return True


def withdraw(conn, key, table="lessons"):
    """Повеќе ја нема во Store; `store_id` останува, за копиите и бројачите на одговори пак да се нејзини."""
    conn.execute(f"UPDATE {table} SET store = NULL WHERE id = ?", (_own(conn, key, table)["id"],))


def _card(x, user_id, have):
    """Заедничкото за објавена лекција и Library."""
    x.update(x.pop("store"))
    x["mine"] = x.pop("owner_id") == user_id
    x["have"] = x["id"] in have
    return x


def listing(conn, user_id):
    """{libraries, lessons}: објавените предмети и лекции, најновите први; user_id е None за гостин."""
    have = {r[0] for r in conn.execute("SELECT l.store_id FROM lessons l JOIN subjects s ON s.id = l.subject_id"
                                       " WHERE s.owner_id = ? AND l.author_id IS NOT NULL", (user_id,))}
    lessons = rows(conn.execute(
        "SELECT l.store_id AS id, l.store, l.parts, l.total_steps AS steps, s.title AS subject, s.level, s.grade, s.owner_id, u.name AS author,"
        " (SELECT COUNT(*) FROM steps t WHERE t.lesson_id = l.id AND t.code IS NOT NULL) AS tasks,"
        " (SELECT COUNT(*) FROM steps t WHERE t.lesson_id = l.id AND t.module IS NOT NULL) AS modules"
        " FROM lessons l JOIN subjects s ON s.id = l.subject_id JOIN users u ON u.id = s.owner_id WHERE l.store IS NOT NULL"
        " ORDER BY json_extract(l.store, '$.at') DESC, l.id DESC"))
    for l in lessons:
        l["parts"] = [p.get("title", "") for p in l["parts"] or []]
        l["mistakes"] = study.mistake_pct(conn.execute("SELECT a.n_right, a.n_wrong FROM answers a JOIN lessons o ON o.id = a.lesson_id"
                                                       " WHERE o.store_id = ? AND o.author_id IS NULL", (l["id"],)))
    have_libs = {r[0] for r in conn.execute("SELECT store_id FROM subjects WHERE owner_id = ? AND from_subject_id IS NOT NULL", (user_id,))}
    libraries = []
    for s in rows(conn.execute("SELECT s.*, u.name AS author FROM subjects s JOIN users u ON u.id = s.owner_id WHERE s.store IS NOT NULL"
                               " ORDER BY json_extract(s.store, '$.at') DESC, s.id DESC")):
        public, _, lectures = _sources(conn, s)
        inside = _lessons(conn, s["id"])
        libraries.append({**{k: s[k] for k in ("store", "level", "grade", "owner_id", "author")}, "id": s["store_id"],
                          "lessons": [l["title"] for l in inside], "steps": sum(l["total_steps"] for l in inside),
                          "lectures": len(lectures), "files": sum(m["kind"] != "recording" for m in public)})
    return {"libraries": [_card(s, user_id, have_libs) for s in libraries], "lessons": [_card(l, user_id, have) for l in lessons]}


def _published(conn, store_id):
    """→ (објавената лекција или None, предметот или None)"""
    lesson = row(conn.execute("SELECT * FROM lessons WHERE store_id = ? AND store IS NOT NULL", (store_id,)).fetchone())
    return lesson, row(conn.execute("SELECT * FROM subjects WHERE id = ?", (lesson["subject_id"],)).fetchone() if lesson else
                       conn.execute("SELECT * FROM subjects WHERE store_id = ? AND store IS NOT NULL", (store_id,)).fetchone())


def inside(conn, store_id):
    """Што има внатре, пред да се земе: насловите на лекциите, деловите и чекорите, и што се споделува; None ако ја нема во Store."""
    lesson, src = _published(conn, store_id)
    if not src:
        return None
    scripts = [dict(study.load_script(conn, l), title=(l["store"] if lesson else l)["title"],
                    mistakes=study.mistake_pct(study.answer_counts(conn, l).values()))
               for l in ([lesson] if lesson else _lessons(conn, src["id"]))]
    public, _, lectures = _sources(conn, src, scripts[0] if lesson else None)
    return {"lessons": [{"title": s["title"], "mistakes": s["mistakes"], "parts": [{"title": p["title"], "steps": [{"title": st["title"], "kind": st["kind"]} for st in p["steps"]]}
                                                        for p in s["lessons"]]} for s in scripts],
            "files": [Path(m["path"]).name for m in public if m["kind"] != "recording"], "lectures": [l["title"] for l in lectures]}


def _place(src, dst):
    """Истиот фајл и кај новиот корисник: тврда врска (снимките се големи), копија ако е друг диск."""
    if src is None or dst.exists():      # src None: фајлот уште не е качен на серверот; записот во базата сепак останува      # shortcut: друг фајл со исто име во тој предмет останува; да се преименува ако почне да се случува
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        part = dst.with_name(dst.name + ".part")
        shutil.copy2(src, part)
        part.replace(dst)


def _copy_lectures(conn, sid, lectures):
    """→ {број кај авторот: број кај корисникот}; истото предавање не се додава двапати."""
    there = {r["num"]: (r["title"], r["file"], r["source_url"]) for r in
             conn.execute("SELECT num, title, file, source_url FROM lectures WHERE subject_id = ?", (sid,))}
    nums = {}
    for l in lectures:
        key = (l["title"], l["file"], l["source_url"])
        num = next((n for n, k in there.items() if k == key), None)
        if num is None:
            num, i = l["num"], len(there) + 1
            while num in there:
                num, i = f"{i:02d}", i + 1
            conn.execute("INSERT INTO lectures (subject_id, num, title, file, duration, source_url, transcript) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (sid, num, l["title"], l["file"], l["duration"], l["source_url"], l["transcript"]))
            there[num] = key
        nums[l["num"]] = num
    return nums


def _revideo(conn, author_lesson, copy_lesson, nums):
    """Исечоците во чекорите на копијата одново од авторовата лекција: само предавањата што се споделуваат (nums).
    Се менува само `video`, по ист број и наслов на чекорот; напредокот, картичките и одговорите остануваат."""
    for idx, title, video in conn.execute("SELECT idx, title, video FROM steps WHERE lesson_id = ?", (author_lesson,)).fetchall():
        try:
            clips = json.loads(video or "[]")
        except ValueError:
            continue
        clips = [dict(v, lecture=nums[str(v.get("lecture"))]) for v in _dicts(clips) if str(v.get("lecture")) in nums]
        conn.execute("UPDATE steps SET video = ? WHERE lesson_id = ? AND idx = ? AND title = ?", (study.dumps(clips), copy_lesson, idx, title))


def _refresh(conn, src, subj, lesson, store_id):
    """Веќе земена лекција или предмет: новите 🌐 јавни материјали и снимки на авторот, и исечоците во чекорите."""
    if lesson:
        public, _, lectures = _sources(conn, src, study.load_script(conn, lesson))
        pairs = [(lesson["id"], r[0]) for r in conn.execute("SELECT id FROM lessons WHERE subject_id = ? AND store_id = ?", (subj["id"], store_id))]
    else:
        public, _, lectures = _sources(conn, src)
        pairs = [(l["id"], r[0]) for l in _lessons(conn, src["id"]) if l["store_id"]
                 for r in conn.execute("SELECT id FROM lessons WHERE subject_id = ? AND store_id = ?", (subj["id"], l["store_id"])).fetchall()]
    for m in public:
        _place(study.safe_abs(src, m["path"]), study.abs_path(subj, m["path"]))
        conn.execute("INSERT OR IGNORE INTO materials (subject_id, kind, path, title, citation, public) VALUES (?, ?, ?, ?, ?, 1)",
                     (subj["id"], m["kind"], m["path"], m["title"], m["citation"]))
    nums = _copy_lectures(conn, subj["id"], lectures)
    for author_lesson, copy_lesson in pairs:
        _revideo(conn, author_lesson, copy_lesson, nums)


def _copy_modules(conn, src_id, sid, names, store_id):
    """→ {име кај авторот: име кај корисникот}; друг модул со исто име останува."""
    out = {}
    for name in names:
        m = conn.execute("SELECT title, html FROM modules WHERE subject_id = ? AND name = ?", (src_id, name)).fetchone()
        if not m:
            continue
        there = conn.execute("SELECT html FROM modules WHERE subject_id = ? AND name = ?", (sid, name)).fetchone()
        out[name] = name if not there or there[0] == m["html"] else f"{store_id}-{name}"
        conn.execute("INSERT OR IGNORE INTO modules (subject_id, name, title, html) VALUES (?, ?, ?, ?)", (sid, out[name], m["title"], m["html"]))
    return out


def _copy_frame(conn, src, sid, public):
    """Рамката на предметот: содржината на јавните книги и програмата. → дали стандардите од лекциите важат и кај корисникот"""
    for m in public:
        if not conn.execute("SELECT 1 FROM topics WHERE subject_id = ? AND file = ?", (sid, m["path"])).fetchone():
            conn.execute("INSERT INTO topics (subject_id, file, title, page, page_end, level, ord)"
                         " SELECT ?, file, title, page, page_end, level, ord FROM topics WHERE subject_id = ? AND file = ?", (sid, src["id"], m["path"]))
    programs = [m for m in public if m["kind"] == "program"]
    if conn.execute("SELECT 1 FROM materials WHERE subject_id = ? AND role = 'official'", (sid,)).fetchone():
        return False                     # корисникот веќе си додал своја програма
    official = any(m["role"] == "official" for m in programs)
    for m in programs:
        conn.execute("UPDATE materials SET role = ?, data = ? WHERE subject_id = ? AND path = ?",
                     (m["role"], study.dumps(m["data"]) if m["data"] else None, sid, m["path"]))
    if official and src["program"]:
        conn.execute("UPDATE subjects SET program = ?, toc_mode = ? WHERE id = ?", (study.dumps(src["program"]), src["toc_mode"], sid))
    return official


def take(conn, user_id, store_id):
    """Копија на објавената лекција или Library кај корисникот → slug на неговиот предмет, или None ако ја нема во Store.
    Лекциите од ист предмет одат во ист предмет. Кај Library отворена станува истата лекција што е отворена кај авторот
    (ако нема таква, првата); другите и претходната одат во архива."""
    conn.execute("BEGIN IMMEDIATE")      # два клика еден по друг не прават две копии
    lesson, src = _published(conn, store_id)
    if not src:
        return None
    mine = conn.execute("SELECT s.slug, l.id FROM lessons l JOIN subjects s ON s.id = l.subject_id WHERE l.store_id = ? AND s.owner_id = ?" if lesson else
                        "SELECT slug FROM subjects WHERE store_id = ? AND owner_id = ?", (store_id, user_id)).fetchone()
    if mine:                             # своја, или веќе земена: само се отвора (лекцијата и ако е во архива)
        copy = row(conn.execute("SELECT * FROM subjects WHERE slug = ?", (mine[0],)).fetchone())
        if copy["id"] != src["id"]:      # земена порано: она што авторот во меѓувреме го направил 🌐 јавно стигнува и тука
            _refresh(conn, src, copy, lesson, store_id)
        study.command(conn, user_id, {"cmd": "subject", "slug": mine[0]})
        if lesson:
            study.command(conn, user_id, {"cmd": "archive_reopen", "id": mine[1]})
        return mine[0]

    old = conn.execute("SELECT slug FROM subjects WHERE owner_id = ? AND from_subject_id = ?", (user_id, src["id"])).fetchone()
    if old:
        slug = old[0]
        study.command(conn, user_id, {"cmd": "subject", "slug": slug})
    else:
        slug = study.create_subject(conn, user_id, src["title"] if lesson else src["store"]["title"], src["level"], src["grade"])
        conn.execute("UPDATE subjects SET from_subject_id = ? WHERE slug = ?", (src["id"], slug))
    subj = row(conn.execute("SELECT * FROM subjects WHERE slug = ?", (slug,)).fetchone())
    sid = subj["id"]

    if lesson:
        scripts = [(store_id, dict(study.load_script(conn, lesson), title=lesson["store"]["title"]))]
        public, _, lectures = _sources(conn, src, scripts[0][1])
    else:
        conn.execute("UPDATE subjects SET store_id = ? WHERE id = ?", (store_id, sid))
        have = {r[0] for r in conn.execute("SELECT store_id FROM lessons WHERE subject_id = ?", (sid,))}
        scripts, opened = [], False
        for l in _lessons(conn, src["id"]):
            if not l["store_id"]:        # и необјавена посебно: по него одговорите од копијата се бројат кај авторот
                l["store_id"] = secrets.token_hex(8)
                conn.execute("UPDATE lessons SET store_id = ? WHERE id = ?", (l["store_id"], l["id"]))
            if l["store_id"] not in have:
                scripts.append((l["store_id"], study.load_script(conn, l)))
                if l["status"] == "active" and not opened:      # отворената лекција на авторот е отворена и во копијата, не најстарата
                    opened = True
                    scripts.insert(0, scripts.pop())
        public, _, lectures = _sources(conn, src)
    for m in sorted(public, key=lambda m: m["path"] != src["main_file"]):      # главната книга на авторот прва: таа станува главна
        _place(study.safe_abs(src, m["path"]), study.abs_path(subj, m["path"]))
        conn.execute("INSERT OR IGNORE INTO materials (subject_id, kind, path, title, citation, public) VALUES (?, ?, ?, ?, ?, 1)",
                     (sid, m["kind"], m["path"], m["title"], m["citation"]))
        if m["kind"] == "literature" and m["path"].lower().endswith(".pdf"):
            conn.execute("UPDATE subjects SET main_file = ? WHERE id = ? AND main_file IS NULL", (m["path"], sid))
    standards = not lesson and _copy_frame(conn, src, sid, public)
    nums = _copy_lectures(conn, sid, lectures)
    if not lesson:                       # лекциите што веќе ги има од истиот предмет: и нивните исечоци се освежуваат
        for l in _lessons(conn, src["id"]):
            for (copy_id,) in conn.execute("SELECT id FROM lessons WHERE subject_id = ? AND store_id = ?", (sid, l["store_id"])).fetchall():
                _revideo(conn, l["id"], copy_id, nums)

    from .generate import insert_lesson
    for lesson_store_id, script in reversed(scripts):      # првата лекција последна: таа останува активна, а во архивата се по ред
        modules = _copy_modules(conn, src["id"], sid, {st["module"] for st in _steps(script) if st["module"]}, lesson_store_id)
        for st in _steps(script):
            st["module"] = modules.get(st["module"])
            st["video"] = [dict(v, lecture=nums[str(v.get("lecture"))]) for v in _dicts(st["video"]) if str(v.get("lecture")) in nums]
            if not standards:
                st["standard"] = None    # броевите важат само за програмата на авторот
        ctx = study.Ctx(conn, user_id)
        if ctx.lesson:
            done = conn.execute("SELECT COUNT(*) FROM progress WHERE user_id = ? AND lesson_id = ?", (user_id, ctx.lesson["id"])).fetchone()[0]
            study.archive_current(ctx, done >= ctx.lesson["total_steps"])
        lid = insert_lesson(conn, subj, script, None, origin=f"store:{lesson_store_id}", lang=script["lang"])
        conn.execute("UPDATE lessons SET store_id = ?, author_id = ? WHERE id = ?", (lesson_store_id, src["owner_id"], lid))
    return slug
