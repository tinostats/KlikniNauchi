#!/usr/bin/env python3
"""Увоз на предметите од PdfCraft Study (`.study/`) во базата на Кликни Научи.

Ги чита папките `.study/` САМО ЗА ЧИТАЊЕ: на оригиналите не се менува ништо.
Базата се прави одново секој пат (`data/app.db`), па скриптата може да се пушта колку пати сакаш.

    python scripts/import_study.py                 # трите предмети од KINGSTON
    python scripts/import_study.py --db /tmp/t.db  # друга база
    python scripts/import_study.py --subject "/патека/до/предмет::Наслов::faculty"

Само стандардна Python библиотека (3.9+), без pip.
"""
import argparse
import collections
import glob
import html
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCHEMA = REPO / "db" / "schema.sql"

DEFAULT_SUBJECTS = [
    ("/media/tino/KINGSTON/finki/vis", "Веројатност и статистика", "faculty"),
    ("/media/tino/KINGSTON/pmf/metricki", "Метрички простори", "faculty"),
    ("/media/tino/KINGSTON/pmf/Финансиска математика", "Финансиска математика", "faculty"),
]

MATERIAL_EXT = {
    ".pdf": "literature", ".djvu": "literature", ".epub": "literature",
    ".pptx": "slides", ".ppt": "slides",
    ".webm": "recording", ".mp4": "recording", ".mkv": "recording", ".mp3": "recording", ".m4a": "recording",
}
SKIP_DIRS = {".study", ".git", "node_modules", "__pycache__", ".raw"}
TEST_WORDS = ("тест", "test", "kol", "колоквиум", "испит", "ispit")


# ─────────────────────────────────────────────────────────────── помошни

def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        print(f"  !! не можам да го прочитам {path}: {e}")
        return None


def load_jsonl(path):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                print(f"  !! лош ред {i} во {path}")
    return rows


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def dumps(v):
    return None if v is None else json.dumps(v, ensure_ascii=False)


def slugify(text):
    tr = str.maketrans({
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ѓ": "gj", "е": "e", "ж": "zh", "з": "z", "ѕ": "dz",
        "и": "i", "ј": "j", "к": "k", "л": "l", "љ": "lj", "м": "m", "н": "n", "њ": "nj", "о": "o", "п": "p",
        "р": "r", "с": "s", "т": "t", "ќ": "kj", "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "ch", "џ": "dzh",
        "ш": "sh",
    })
    s = text.lower().translate(tr)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "predmet"


def title_ts(name):
    """`1794339123-Глава-3-…` → 1794339123."""
    m = re.match(r"(\d{9,11})", name)
    return int(m.group(1)) if m else None


def html_title(text):
    m = re.search(r"<title>(.*?)</title>", text or "", re.S | re.I)
    return html.unescape(m.group(1).strip()) if m else None


# ─────────────────────────────────────────────────────────────── предмет

class SubjectImport:
    def __init__(self, db, user_id, folder, title, level):
        self.db = db
        self.user_id = user_id
        self.folder = Path(folder)
        self.study = self.folder / ".study"
        self.title = title
        self.level = level
        self.counts = collections.Counter()
        self.known_files = set()   # сите релативни патеки што ги знаеме (материјали + линкови)
        self.topics = []           # (id, file, page, page_end, level)

    # — подготовка ——————————————————————————————————————————————

    def run(self):
        if not self.study.is_dir():
            print(f"!! {self.folder}: нема .study/, прескокнувам")
            return None
        print(f"\n== {self.title}  ({self.folder})")
        notes = read_text(self.study / "notes.md")
        cur = self.db.execute(
            "INSERT INTO subjects (slug, title, level, source, owner_id, folder, style_rules, created_at)"
            " VALUES (?, ?, ?, 'user', ?, ?, ?, ?)",
            (self.unique_slug(slugify(self.title)), self.title, self.level, self.user_id,
             str(self.folder), notes, int(time.time())))
        self.sid = cur.lastrowid

        self.import_materials()
        lesson_files = self.collect_lessons()
        for _, _, data in lesson_files:
            self.collect_link_files(data)
        self.import_topics()
        self.main_file = self.guess_main_file(lesson_files)
        self.db.execute("UPDATE subjects SET main_file = ? WHERE id = ?", (self.main_file, self.sid))
        for origin, meta, data in lesson_files:
            self.import_lesson(origin, meta, data)
        self.import_modules()
        self.import_lectures()
        self.import_tests()
        self.import_srs()
        self.import_events()
        self.import_chat()
        self.update_topic_exam_counts()
        return self.counts

    def unique_slug(self, base):
        slug, n = base, 2
        while self.db.execute("SELECT 1 FROM subjects WHERE slug = ?", (slug,)).fetchone():
            slug, n = f"{base}-{n}", n + 1
        return slug

    # — материјали ——————————————————————————————————————————————

    def import_materials(self):
        for root, dirs, files in os.walk(self.folder):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            for name in sorted(files):
                rel = os.path.relpath(os.path.join(root, name), self.folder)
                low = rel.lower()
                is_test = any(w in low for w in TEST_WORDS)
                ext = Path(name).suffix.lower()
                kind = MATERIAL_EXT.get(ext)
                if kind is None and is_test and ext in (".jpg", ".jpeg", ".png"):
                    kind = "test"          # фотографии од стари колоквиуми и испити
                if not kind:
                    continue
                if kind == "literature" and is_test:
                    kind = "test"
                self.db.execute(
                    "INSERT OR IGNORE INTO materials (subject_id, kind, path, title, public) VALUES (?, ?, ?, ?, 0)",
                    (self.sid, kind, rel, Path(name).stem))
                self.known_files.add(rel)
                self.counts["материјали"] += 1

    def collect_link_files(self, data):
        for part in data.get("lessons", []):
            for s in part.get("steps", []):
                if s.get("file"):
                    self.known_files.add(s["file"])
                for l in s.get("links") or []:
                    if l.get("file"):
                        self.known_files.add(l["file"])

    # — содржина (toc) ——————————————————————————————————————————

    def resolve_toc_file(self, toc_name):
        """`toc-Литература-20261027_verojatnost.pdf.json` → `Литература-20261027/verojatnost.pdf`."""
        flat = toc_name[len("toc-"):-len(".json")]
        for f in self.known_files:
            if f.replace("/", "_") == flat or f == flat:
                return f
        return flat

    def import_topics(self):
        ord_ = 0
        for path in sorted(self.study.glob("toc-*.json")):
            entries = load_json(path) or []
            file = self.resolve_toc_file(path.name)
            entries = [e for e in entries if isinstance(e, dict) and e.get("title")]
            for i, e in enumerate(entries):
                lvl = int(e.get("level") or 0)
                page = e.get("page")
                end = None
                for nxt in entries[i + 1:]:          # до следниот наслов на исто или повисоко ниво
                    if int(nxt.get("level") or 0) <= lvl and nxt.get("page"):
                        end = max(int(nxt["page"]) - 1, int(page or 0))
                        break
                cur = self.db.execute(
                    "INSERT INTO topics (subject_id, file, title, page, page_end, level, ord) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (self.sid, file, e["title"], page, end, lvl, ord_))
                self.topics.append((cur.lastrowid, file, page, end, lvl))
                ord_ += 1
                self.counts["теми"] += 1

    def topic_for(self, file, page):
        """Најдлабоката тема од содржината што ја содржи (file, page)."""
        if not page:
            return None
        best = None
        for tid, tfile, tpage, tend, lvl in self.topics:
            if tfile != file or tpage is None or page < tpage:
                continue
            if tend is not None and page > tend:
                continue
            if best is None or lvl >= best[1]:
                best = (tid, lvl)
        return best[0] if best else None

    # — лекции ——————————————————————————————————————————————————

    def collect_lessons(self):
        """[(origin, meta, data)], без дупликати: исти наслов + број на чекори → се чува најновата."""
        found = []
        active = self.study / "lesson.json"
        if active.exists():
            data = load_json(active)
            if data:
                found.append(("lesson.json", {"status": "active", "ts": int(active.stat().st_mtime),
                                              "progress": load_json(self.study / "progress.json")}, data))
        for d in sorted(self.study.glob("archive/*/")):
            lf = d / "lesson.json"
            data = load_json(lf) if lf.exists() else None
            if data:
                found.append((f"archive/{d.name}/lesson.json",
                              {"status": "archived", "ts": title_ts(d.name), "archive": d.name,
                               "progress": load_json(d / "progress.json") if (d / "progress.json").exists() else None},
                              data))
        for f in sorted(self.study.glob("archive/vraten-*.json")):
            data = load_json(f)
            if data:
                found.append((f"archive/{f.name}", {"status": "archived", "ts": int(f.stat().st_mtime),
                                                    "progress": None, "recovered": True}, data))

        def nsteps(d):
            return sum(len(p.get("steps", [])) for p in d.get("lessons", []))

        best = {}
        for item in found:
            origin, meta, data = item
            k = (data.get("title", "").strip(), nsteps(data))
            old = best.get(k)
            # предност: активна > архивирана > вратена; потоа понова
            rank = (meta["status"] == "active", not meta.get("recovered"), meta.get("ts") or 0)
            if old is None or rank > old[0]:
                best[k] = (rank, item)
        kept = [v[1] for v in best.values()]
        skipped = len(found) - len(kept)
        if skipped:
            self.counts["дупликат-лекции (прескокнати)"] += skipped
        return sorted(kept, key=lambda it: it[1].get("ts") or 0)

    def guess_main_file(self, lesson_files):
        """Главниот PDF: за чекорите без `file`. Од „(name.pdf, стр…)“ во насловите, или најчестиот PDF."""
        names = collections.Counter()
        for _, _, data in lesson_files:
            for m in re.finditer(r"\(([^,()]+\.pdf)", data.get("title", "")):
                names[m.group(1).strip()] += 1
        for name, _ in names.most_common():
            for f in sorted(self.known_files):
                if f.endswith("/" + name) or f == name:
                    return f
        tocs = sorted(self.study.glob("toc-*.json"))
        if tocs:
            return self.resolve_toc_file(tocs[0].name)
        pdfs = collections.Counter(f for f in self.known_files if f.lower().endswith(".pdf"))
        return pdfs.most_common(1)[0][0] if pdfs else None

    def lesson_main_file(self, data):
        """PDF-от за чекорите без `file` во оваа лекција (тоа беше PDF-от отворен во PdfCraft).

        1. Патека или име на датотека спомнато во насловот/позадината (прво главниот PDF на предметот).
        2. Клучни зборови: „учебник“ → книга, „збирк“ → збирка, „скрипт“ → скрипта.
        3. Главниот PDF на предметот.
        """
        bg = [str(b) for b in data.get("background") or []]
        pdfs = sorted((f for f in self.known_files if f.lower().endswith(".pdf")), key=len)
        # Прво насловот и првата реченица од позадината (таму стои „Делот е Глава N од учебникот“),
        # па дури потоа целата позадина (таа набројува и споредни извори).
        for text in (" ".join([data.get("title", "")] + bg[:1]), " ".join([data.get("title", "")] + bg)):
            low = text.lower()
            if self.main_file and (self.main_file in text or Path(self.main_file).name in text):
                return self.main_file
            for f in pdfs:
                if f in text:
                    return f
            for f in pdfs:
                if Path(f).name in text:
                    return f
            for word, needles in (("учебник", ("книга", "учебник")), ("збирк", ("збирка", "zbirka")),
                                  ("скрипт", ("скрипта", "skripta"))):
                if word in low:
                    for needle in needles:
                        for f in pdfs:
                            if needle in Path(f).name.lower():
                                return f
        return self.main_file

    def import_lesson(self, origin, meta, data):
        parts, steps = [], []
        main = self.lesson_main_file(data)
        if not hasattr(self, "history_complete"):
            self.history_complete = {h.get("archive"): bool(h.get("complete"))
                                     for h in load_jsonl(self.study / "history.jsonl") if h.get("archive")}
        for p in data.get("lessons", []):
            parts.append({"title": p.get("title", ""), "background": p.get("background") or []})
            for s in p.get("steps", []):
                steps.append((len(parts) - 1, s))
        prog = meta.get("progress") or {}
        done_n = len([i for i in prog.get("done") or [] if isinstance(i, int) and 0 <= i < len(steps)])
        complete = 0
        if meta["status"] == "archived":
            complete = int(self.history_complete.get(meta.get("archive"), bool(steps) and done_n >= len(steps)))
        cur = self.db.execute(
            "INSERT INTO lessons (subject_id, title, status, origin, background, exam_summary, parts, total_steps,"
            " complete, cursor, created_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.sid, data.get("title") or "(без наслов)", meta["status"], origin,
             dumps(data.get("background") or []), dumps(data.get("exam_summary") or []), dumps(parts),
             len(steps), complete, dumps(prog.get("cursor")), meta.get("ts"),
             meta.get("ts") if meta["status"] == "archived" else None))
        lid = cur.lastrowid
        for idx, (part, s) in enumerate(steps):
            file = s.get("file") or main
            page = s.get("page")
            self.db.execute(
                "INSERT INTO steps (lesson_id, idx, part, title, kind, file, page, note, explain, links, module,"
                " video, exam, topic_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (lid, idx, part, s.get("title") or f"Чекор {idx + 1}", s.get("kind"), file, page,
                 s.get("note"), s.get("explain"), dumps(s.get("links") or []), s.get("module"),
                 dumps(s.get("video") or []), dumps(s.get("exam")), self.topic_for(file, page)))
            self.counts["чекори"] += 1
        done_at = meta.get("ts")
        for i in prog.get("done") or []:
            if isinstance(i, int) and 0 <= i < len(steps):
                self.db.execute("INSERT OR IGNORE INTO progress (user_id, lesson_id, step_idx, done_at) VALUES (?, ?, ?, ?)",
                                (self.user_id, lid, i, done_at))
                self.counts["завршени чекори"] += 1
        self.counts["лекции (активни)" if meta["status"] == "active" else "лекции (архива)"] += 1

    # — модули, предавања ————————————————————————————————————————

    def import_modules(self):
        for f in sorted(self.study.glob("modules/*.html")):
            text = read_text(f)
            if text is None:
                continue
            self.db.execute("INSERT OR REPLACE INTO modules (subject_id, name, title, html) VALUES (?, ?, ?, ?)",
                            (self.sid, f.name, html_title(text), text))
            self.counts["модули"] += 1

    def import_lectures(self):
        idx = load_json(self.study / "lectures.json") if (self.study / "lectures.json").exists() else None
        for l in (idx or {}).get("lectures", []):
            tpath = self.folder / l["transcript"] if l.get("transcript") else None
            transcript = read_text(tpath) if tpath else None
            self.db.execute(
                "INSERT OR REPLACE INTO lectures (subject_id, num, title, file, duration, source_url, transcript)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self.sid, l.get("lecture"), l.get("title", ""), l.get("file"), l.get("duration"),
                 l.get("source"), transcript))
            self.counts["предавања"] += 1
            if transcript:
                self.counts["транскрипти"] += 1

    # — тестови, обиди, грешки ——————————————————————————————————

    def import_tests(self):
        for d in sorted(self.study.glob("exams/*/")):
            exam = load_json(d / "exam.json") if (d / "exam.json").exists() else None
            if not exam:
                continue
            key = load_json(d / "key.json") if (d / "key.json").exists() else None
            review = load_json(d / "review.json") if (d / "review.json").exists() else None
            ext = str(exam.get("id") or d.name)
            cur = self.db.execute(
                "INSERT INTO tests (subject_id, ext_id, title, kind, mode, source, duration_min, max_points, tasks,"
                " answer_key, created_at) VALUES (?, ?, ?, ?, 'written', ?, ?, ?, ?, ?, ?)",
                (self.sid, ext, exam.get("title", "Тест"), exam.get("kind") or "mock", exam.get("source"),
                 exam.get("duration_min"), exam.get("max_points"), dumps(exam.get("tasks") or []),
                 dumps((key or {}).get("tasks")), title_ts(ext)))
            tid = cur.lastrowid
            self.counts["тестови"] += 1
            if key:
                self.counts["тестови со клуч"] += 1

            images = sorted(os.path.relpath(p, self.folder) for p in glob.glob(str(d / "answers" / "*")))
            if exam.get("started") or exam.get("submitted") or review:
                cur = self.db.execute(
                    "INSERT INTO attempts (test_id, user_id, started_at, finished_at, spent_min, answer_images,"
                    " score, max_points, grade, review) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (tid, self.user_id, exam.get("started"), exam.get("submitted"),
                     exam.get("spent_min") or (review or {}).get("time_min"), dumps(images),
                     (review or {}).get("score"), (review or {}).get("max") or exam.get("max_points"),
                     (review or {}).get("grade"), dumps(review)))
                aid = cur.lastrowid
                self.counts["обиди"] += 1
                if review:
                    self.counts["прегледи"] += 1
                    self.import_review_mistakes(review, aid, exam.get("submitted"))

    def import_review_mistakes(self, review, attempt_id, when):
        for t in review.get("tasks") or []:
            lost = None
            if isinstance(t.get("max"), (int, float)) and isinstance(t.get("points"), (int, float)):
                lost = t["max"] - t["points"]
            for m in t.get("mistakes") or []:
                if not m:
                    continue
                self.db.execute(
                    "INSERT INTO mistakes (user_id, subject_id, title, description, advice, source, source_id,"
                    " points_lost, created_at) VALUES (?, ?, ?, ?, ?, 'test', ?, ?, ?)",
                    (self.user_id, self.sid, t.get("title"), m, t.get("advice"), attempt_id, lost, when))
                self.counts["грешки"] += 1

    # — повторување, настани ————————————————————————————————————

    def import_srs(self):
        data = load_json(self.study / "srs.json") if (self.study / "srs.json").exists() else None
        for k, v in (data or {}).items():
            file = v.get("file") or self.main_file
            self.db.execute(
                "INSERT OR REPLACE INTO srs_items (user_id, subject_id, key, title, kind, note, explain, file, page,"
                " video, box, due, reviews, source, topic_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.user_id, self.sid, v.get("key") or k, v.get("title") or k, v.get("kind"), v.get("note"),
                 v.get("explain"), file, v.get("page"), dumps(v.get("video") or []), int(v.get("box") or 0),
                 v.get("due"), dumps(v.get("reviews") or []), v.get("source"), self.topic_for(file, v.get("page"))))
            self.counts["картички за повторување"] += 1

    def import_events(self):
        titles = {r[1]: r[0] for r in self.db.execute(
            "SELECT l.id, json_extract(p.value, '$.title') FROM lessons l, json_each(l.parts) p WHERE l.subject_id = ?",
            (self.sid,))}
        for e in load_jsonl(self.study / "log.jsonl"):
            if not e.get("start"):
                continue
            label = e.get("lesson") or None
            self.db.execute(
                "INSERT INTO events (user_id, subject_id, kind, start_at, end_at, tz, lesson_id, label, data)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.user_id, self.sid, e.get("kind") or "study", e["start"], e.get("end"), int(e.get("tz") or 3600),
                 titles.get(label), label, dumps({"review": e["review"]}) if e.get("review") else None))
            self.counts["настани (учење/вежбање)"] += 1
        for h in load_jsonl(self.study / "history.jsonl"):
            if not h.get("finished"):
                continue
            self.db.execute(
                "INSERT INTO events (user_id, subject_id, kind, start_at, label, data) VALUES (?, ?, 'lesson_archived', ?, ?, ?)",
                (self.user_id, self.sid, h["finished"], h.get("title"),
                 dumps({"done": h.get("done"), "total": h.get("total"), "complete": h.get("complete")})))
            self.counts["настани (архивирани лекции)"] += 1

    def import_chat(self):
        data = load_json(self.study / "chat.json") if (self.study / "chat.json").exists() else None
        if not (isinstance(data, list) and len(data) == 2 and isinstance(data[1], list)):
            return
        session, msgs = data
        ts = int((self.study / "chat.json").stat().st_mtime)
        for m in msgs:
            if isinstance(m, list) and len(m) == 2 and isinstance(m[1], str):
                self.db.execute("INSERT INTO chats (user_id, subject_id, me, text, ts) VALUES (?, ?, ?, ?, ?)",
                                (self.user_id, self.sid, 1 if m[0] else 0, m[1], ts))
                self.counts["пораки во разговорот"] += 1
        if isinstance(session, str) and session:
            self.db.execute("INSERT OR REPLACE INTO subject_state (user_id, subject_id, chat_session) VALUES (?, ?, ?)",
                            (self.user_id, self.sid, session))

    def update_topic_exam_counts(self):
        rows = self.db.execute(
            "SELECT s.topic_id, SUM(COALESCE(json_extract(s.exam, '$.count'), 0)) FROM steps s"
            " JOIN lessons l ON l.id = s.lesson_id WHERE l.subject_id = ? AND s.topic_id IS NOT NULL GROUP BY s.topic_id",
            (self.sid,)).fetchall()
        for tid, n in rows:
            self.db.execute("UPDATE topics SET exam_count = ? WHERE id = ?", (int(n or 0), tid))


# ─────────────────────────────────────────────────────────────── главно

def parse_subject(spec):
    parts = spec.split("::")
    folder = parts[0]
    title = parts[1] if len(parts) > 1 and parts[1] else Path(folder).name
    level = parts[2] if len(parts) > 2 and parts[2] else "faculty"
    return folder, title, level


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(REPO / "data" / "app.db"), help="патека до базата (стандардно data/app.db)")
    ap.add_argument("--subject", action="append", help="'папка::наслов::ниво'; може повеќе пати")
    ap.add_argument("--user", default="Тино", help="име на корисникот на кој му припаѓа напредокот")
    a = ap.parse_args()

    subjects = [parse_subject(s) for s in a.subject] if a.subject else DEFAULT_SUBJECTS
    db_path = Path(a.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_suffix(".importing")
    if tmp.exists():
        tmp.unlink()

    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA.read_text(encoding="utf-8"))
    uid = db.execute("INSERT INTO users (name, level, consent_analytics, provider, created_at) VALUES (?, 'faculty', 1, 'claude', ?)",
                     (a.user, int(time.time()))).lastrowid

    total = collections.Counter()
    ok = 0
    for folder, title, level in subjects:
        counts = SubjectImport(db, uid, folder, title, level).run()
        if counts is None:
            continue
        ok += 1
        for k in sorted(counts):
            print(f"   {k:32} {counts[k]:>6}")
        total.update(counts)
    last = db.execute("SELECT subject_id FROM events WHERE user_id = ? ORDER BY COALESCE(end_at, start_at) DESC LIMIT 1",
                      (uid,)).fetchone()
    if last:
        db.execute("UPDATE users SET current_subject_id = ? WHERE id = ?", (last[0], uid))
    db.commit()
    db.close()

    if not ok:
        tmp.unlink()
        sys.exit("!! Ниеден предмет не е увезен. Базата не е сменета.")
    os.replace(tmp, db_path)      # старата база се заменува дури кога новата е готова
    print(f"\n✅ {ok} предмети → {db_path}")
    for k in ("лекции (активни)", "лекции (архива)", "чекори", "модули", "тестови", "обиди", "грешки",
              "картички за повторување", "транскрипти"):
        print(f"   {k:32} {total[k]:>6}")


if __name__ == "__main__":
    main()
