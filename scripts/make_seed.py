#!/usr/bin/env python3
"""Демо-база за јавниот сервер, од твојата data/app.db (оригиналот и папките со материјали само се читаат).

    python3 scripts/make_seed.py                 # seed/app.db + ~/klikni-seed/materijali.tar (PDF) + snimki.tar (видеа од лекциите)
    python3 scripts/make_seed.py --no-videos     # без snimki.tar

seed/app.db (оди во git):
  - само демо-курсевите (SUBJECTS), сопственик е сметката „Кликни Научи“ (без лозинка што некој ја знае);
  - без лични податоци: другите корисници, сесии, напредок, настани, картички, разговори, грешки, обиди и одговори се бришат;
  - курсевите се објавени во Библиотеката, па секој гостин добива своја копија;
  - книгите од PRIVATE не се споделуваат (авторски права): лекциите ги цитираат, но фајлот не е на серверот.
Tar-овите (НЕ во git) се качуваат на серверот преку /admin (види docs/DEPLOY.md).
"""
import argparse
import hashlib
import json
import os
import secrets
import sqlite3
import sys
import tarfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

SUBJECTS = {   # slug во твојата база → опис во Библиотеката
    "verojatnost-i-statistika": "Факултет (ФИНКИ): простор на веројатност, условна веројатност, случајни променливи и распределби. Со исечоци од снимените предавања.",
    "makedonski-jazik-za-treto-oddelenie": "Основно училиште, 3. одделение, според наставната програма на Бирото за развој на образованието.",
}
SKIP_LESSONS = ["montgomery"]   # лекции што не одат во демото (наслов содржи)
PRIVATE = ["montgomery", "introduction_to_probability", "zbirka resenih", "zbirka_zadataka", "libgen", "springer"]

PERSONAL = ["sessions", "progress", "answers", "events", "srs_items", "chats", "mistakes", "attempts", "subject_state"]
PER_SUBJECT = ["materials", "topics", "lessons", "modules", "lectures", "tests"]


def scrypt_unknown():
    """Лозинка што никој не ја знае (ист формат како auth.py), за сметката-автор."""
    salt = secrets.token_bytes(16)
    raw = secrets.token_urlsafe(32).encode()
    return f"{salt.hex()}${hashlib.scrypt(raw, salt=salt, n=2 ** 14, r=8, p=1).hex()}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(REPO / "data" / "app.db"))
    ap.add_argument("--out", default=str(Path.home() / "klikni-seed"))
    ap.add_argument("--no-videos", action="store_true")
    a = ap.parse_args()

    src = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    seed = REPO / "seed" / "app.db"
    seed.parent.mkdir(exist_ok=True)
    tmp = seed.with_name("app.db.part")
    tmp.unlink(missing_ok=True)
    dst = sqlite3.connect(tmp)
    src.backup(dst)                      # доследна копија и додека серверот работи
    src.close()
    c = dst
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = OFF")

    subj = {r["slug"]: dict(r) for r in c.execute("SELECT * FROM subjects")}
    keep = [s for s in SUBJECTS if s in subj]
    missing = [s for s in SUBJECTS if s not in subj]
    if missing:
        print("!! Ги нема во базата:", ", ".join(missing))
    ids = [subj[s]["id"] for s in keep]
    q = ",".join("?" * len(ids))
    owner = subj[keep[0]]["owner_id"]

    for t in PERSONAL:
        c.execute(f"DELETE FROM {t}")
    for t in PER_SUBJECT:
        c.execute(f"DELETE FROM {t} WHERE subject_id NOT IN ({q})", ids)
    for pat in SKIP_LESSONS:
        c.execute("DELETE FROM lessons WHERE lower(title) LIKE ?", (f"%{pat}%",))
    c.execute("DELETE FROM steps WHERE lesson_id NOT IN (SELECT id FROM lessons)")
    c.execute(f"DELETE FROM subjects WHERE id NOT IN ({q})", ids)
    c.execute(f"UPDATE subjects SET owner_id = ? WHERE id IN ({q})", [owner, *ids])
    c.execute("DELETE FROM users WHERE id != ?", (owner,))
    c.execute("UPDATE users SET name = 'Кликни Научи', username = 'klikni-nauchi', email = NULL, password = ?, provider = 'vezilka',"
              " consent_analytics = 0, activity = NULL, study_active = 0, settings = NULL, current_subject_id = ? WHERE id = ?",
              (scrypt_unknown(), ids[0], owner))
    c.execute("UPDATE lessons SET author_id = NULL")

    # секој курс има отворена лекција (кај гостинот се отвора истата); ако сите се во архива, најновата
    for sid in ids:
        if not c.execute("SELECT 1 FROM lessons WHERE subject_id = ? AND status = 'active'", (sid,)).fetchone():
            c.execute("UPDATE lessons SET status = 'active', finished_at = NULL WHERE id = (SELECT MAX(id) FROM lessons"
                      " WHERE subject_id = ? AND total_steps > 0)", (sid,))

    # авторски права: овие книги не се споделуваат
    for m in c.execute("SELECT id, path FROM materials").fetchall():
        if any(p in m["path"].lower() for p in PRIVATE):
            c.execute("UPDATE materials SET public = 0 WHERE id = ?", (m["id"],))

    # објави во Библиотеката, папките станат релативни на DATA_DIR на серверот
    for slug in keep:
        s = subj[slug]
        info = json.loads(s["store"]) if s["store"] else {}
        info = {"title": info.get("title") or s["title"], "about": SUBJECTS[slug], "at": info.get("at") or int(time.time())}
        c.execute("UPDATE subjects SET store = ?, store_id = COALESCE(store_id, ?), folder = ? WHERE id = ?",
                  (json.dumps(info, ensure_ascii=False), secrets.token_hex(8), f"@data/subjects/{slug}", s["id"]))

    # кои фајлови одат на серверот: јавните материјали; снимки само тие што ги користат лекциите
    used = {}
    for sid, video in c.execute(f"SELECT l.subject_id, st.video FROM steps st JOIN lessons l ON l.id = st.lesson_id WHERE l.subject_id IN ({q})", ids):
        try:
            for clip in json.loads(video or "[]"):
                used.setdefault(sid, set()).add(str(clip.get("lecture")))
        except (ValueError, AttributeError):
            pass
    files, videos = [], []
    for slug in keep:
        s = subj[slug]
        rec = {r["file"] for r in c.execute("SELECT file FROM lectures WHERE subject_id = ? AND num IN (%s)"
                                            % ",".join("?" * len(used.get(s["id"], ()))), (s["id"], *used.get(s["id"], ())))} \
            if used.get(s["id"]) else set()
        for m in c.execute("SELECT kind, path FROM materials WHERE subject_id = ? AND public = 1", (s["id"],)):
            rel = m["path"]
            if rel.startswith("@own/"):
                path, arc = REPO / "data" / "added" / slug / rel[5:], f"added/{slug}/{rel[5:]}"
            else:
                path, arc = Path(s["folder"]) / rel, f"subjects/{slug}/{rel}"
            if not path.is_file():
                print("   (го нема)", path)
                continue
            if m["kind"] == "recording":
                if rel in rec:
                    videos.append((path, arc))
            else:
                files.append((path, arc))

    c.commit()
    bad = c.execute("PRAGMA foreign_key_check").fetchall()
    if bad:
        print("!! foreign_key_check:", [tuple(b) for b in bad[:5]])
    c.execute("VACUUM")
    c.close()
    tmp.replace(seed)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    def pack(name, items):
        p = out / name
        with tarfile.open(p, "w") as t:
            for path, arc in items:
                t.add(path, arcname=arc)
        mb = p.stat().st_size / 1048576
        print(f"✓ {p}  ({len(items)} фајлови, {mb:.0f} MB)")

    print(f"✓ {seed}  ({seed.stat().st_size / 1048576:.1f} MB): {len(keep)} курсеви — " + ", ".join(subj[s]['title'] for s in keep))
    pack("materijali.tar", files)
    if not a.no_videos:
        pack("snimki.tar", videos)


if __name__ == "__main__":
    sys.exit(main())
