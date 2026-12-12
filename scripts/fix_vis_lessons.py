#!/usr/bin/env python3
"""Поправка на старите лекции од екстензијата (PdfCraft Study) што `import_study.py` ги внесе погрешно.

Во екстензијата чекорот без `file` значеше „главната книга во тој момент“, а `rects` беа редовите од книгата
што се осветлуваат (самата дефиниција/теорема; белешката е само коментар). Увозот:
  1. `file: null` го претвори во ДЕНЕШНАТА главна книга (verojatnost.pdf), иако лекциите „(Montgomery …)“ се од Montgomery;
  2. `rects` ги испушти, па чекорот остана само со кратката белешка.
Скриптата: точната книга во `file`, и текстот од осветлените редови во `explain` (како цитат), каде објаснување немало.
Важи и за копиите на тие лекции (земени од Библиотеката). Пред запишување прави резерва од базата.

    python3 scripts/fix_vis_lessons.py                     # data/app.db, предметот verojatnost-i-statistika
    python3 scripts/fix_vis_lessons.py --dry-run           # само кажува што би сменило
Оригиналните папки (.study, книгите) само се читаат.
"""
import argparse
import json
import re
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def crop_offset(pdf, page):
    """CropBox (x0, y0) на страницата: координатите во `rects` се од CropBox, pdftotext бара MediaBox."""
    out = subprocess.run(["pdfinfo", "-box", "-f", str(page), "-l", str(page), str(pdf)], capture_output=True, text=True).stdout
    m = re.search(r"CropBox:\s+([\d.]+)\s+([\d.]+)", out)
    return (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)


def quote(pdf, page, rects):
    """Текстот во осветлените правоаголници, ред по ред."""
    ox, oy = crop_offset(pdf, page)
    lines = []
    for x0, y0, x1, y1 in rects:
        t = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-r", "72", "-x", str(int(x0 + ox - 1)), "-y", str(int(y0 + oy - 1)),
                            "-W", str(int(x1 - x0 + 3)), "-H", str(int(y1 - y0 + 2)), str(pdf), "-"], capture_output=True, text=True).stdout
        t = " ".join(t.split())
        if t and (not lines or t != lines[-1]):
            lines.append(t)
    q = re.sub(r"-\s+(?=[a-z])", "", " ".join(lines)).strip(" .,;:")     # спојува зборови скршени со цртичка
    # формулите во Montgomery се со посебен фонт и излегуваат како ѓубре: таков цитат подобро да го нема
    return "" if re.search(r"[\x00-\x08\x0b-\x1f\ufffd¿¨´`~\u0002]|\b[0-9][A-Z]\b", q) else q


def flat(lesson_json):
    return [st for p in lesson_json.get("lessons") or [] for st in p.get("steps") or []]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(REPO / "data" / "app.db"))
    ap.add_argument("--subject", default="verojatnost-i-statistika")
    ap.add_argument("--folder", help="друга папка на предметот (за проба)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    db = Path(a.db)
    if not a.dry_run:
        backup = db.with_name(f"{db.name}.pred-fix-{int(time.time())}")
        shutil.copy2(db, backup)
        print("резерва:", backup)
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    s = c.execute("SELECT * FROM subjects WHERE slug = ?", (a.subject,)).fetchone()
    folder = Path(a.folder or s["folder"])
    study = folder / ".study"
    mont = c.execute("SELECT path FROM materials WHERE subject_id = ? AND lower(path) LIKE '%montgomery%'", (s["id"],)).fetchone()
    if not mont:
        raise SystemExit("Нема Montgomery во материјалите на предметот.")
    mont = mont["path"]

    fixed_file = fixed_text = 0
    for l in c.execute("SELECT * FROM lessons WHERE subject_id = ? ORDER BY id", (s["id"],)).fetchall():
        src = study / (l["origin"] or "")
        if not src.is_file():
            print(f"   (нема {src.name} за „{l['title'][:50]}“)")
            continue
        book = mont if "montgomery" in l["title"].lower() else s["main_file"]
        steps = flat(json.loads(src.read_text(encoding="utf-8")))
        db_steps = c.execute("SELECT id, idx, title, file, explain FROM steps WHERE lesson_id = ? ORDER BY idx", (l["id"],)).fetchall()
        for st, d in zip(steps, db_steps):
            if (st.get("title") or "") != (d["title"] or ""):
                print(f"   !! различни наслови во „{l['title'][:40]}“ чекор {d['idx']}: прескокнувам ја лекцијата")
                break
            changes = {}
            if not st.get("file") and d["file"] != book:
                changes["file"] = book
            if st.get("rects") and st.get("page") and not (d["explain"] or "").strip():
                q = quote(folder / (st.get("file") or book), int(st["page"]), st["rects"])
                if q:
                    name = "Montgomery" if book == mont else Path(book).stem
                    changes["explain"] = f"> {q} *({name}, стр. {st['page']})*"
            if changes:
                fixed_file += "file" in changes
                fixed_text += "explain" in changes
                if a.dry_run:
                    print(f"   {l['id']}:{d['idx']} {d['title'][:40]} → {json.dumps(changes, ensure_ascii=False)[:160]}")
                else:
                    c.execute(f"UPDATE steps SET {', '.join(k + ' = ?' for k in changes)} WHERE id = ?", (*changes.values(), d["id"]))
                    # истите чекори во копиите (земени од Библиотеката)
                    if l["store_id"]:
                        for (cid,) in c.execute("SELECT id FROM lessons WHERE store_id = ? AND id != ?", (l["store_id"], l["id"])).fetchall():
                            c.execute(f"UPDATE steps SET {', '.join(k + ' = ?' for k in changes)} WHERE lesson_id = ? AND idx = ? AND title = ?",
                                      (*changes.values(), cid, d["idx"], d["title"]))
    if not a.dry_run:
        c.commit()
    print(f"✓ книга поправена во {fixed_file} чекори, текст од книгата додаден во {fixed_text} чекори" + (" (проба, ништо не е запишано)" if a.dry_run else ""))


if __name__ == "__main__":
    main()
