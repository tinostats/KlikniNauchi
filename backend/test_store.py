"""Проверка на објавување и земање лекции од Store, со привремена база:  python3 backend/test_store.py"""
import json
import os
import sqlite3
import tempfile
from pathlib import Path

tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(DATA_DIR=tmp.name, DB_PATH=str(Path(tmp.name) / "app.db"), USER_ID="1")

from app import auth, coding, config, db, repo, store, study              # noqa: E402  (по околината)
from app.generate import insert_lesson                                    # noqa: E402
from app.main import code_run                                             # noqa: E402

sqlite3.connect(config.DB_PATH).close()
db.migrate()
conn = db.connect()
ana = auth.register(conn, "Ана", "ana@primer.mk", "лозинка123")
boris = auth.register(conn, "Борис", "boris@primer.mk", "лозинка456")


def subj(slug):
    return db.row(conn.execute("SELECT * FROM subjects WHERE slug = ?", (slug,)).fetchone())


def lessons_in(conn, user_id):
    return store.listing(conn, user_id)["lessons"]


def lesson(slug, title, module="<b>1</b>"):
    """Лекција со јавна и скриена книга, снимка-линк, скриена снимка, модул и задача со код."""
    conn.execute("INSERT OR REPLACE INTO modules (subject_id, name, html) VALUES (?, 'm.html', ?)", (subj(slug)["id"], module))
    steps = [
        {"title": "А", "kind": "note", "file": "Литература/javna.pdf", "page": 3, "explain": "текст", "module": "m.html", "standard": "1.1.1",
         "video": [{"lecture": "01", "start": 5, "end": 9}, {"lecture": "02", "start": 1, "end": 2}]},
        {"title": "Б", "kind": "exercise", "file": "Литература/skriena.pdf", "page": 7,
         "code": {"language": "java", "starter": "", "solution": "x", "tests": [{"input": "", "output": "1"}] * 3}}]
    return insert_lesson(conn, subj(slug), {"title": title, "background": ["б"], "lessons": [{"title": "Дел", "steps": steps}]}, None, "тест")


predmet = study.create_subject(conn, ana, "Структурно програмирање", "faculty")
for name, kind in (("javna.pdf", "literature"), ("skriena.pdf", "literature"), ("neupotrebena.pdf", "literature")):
    study.add_material(conn, predmet, name, lambda p: p.write_bytes(p.name.encode()), kind)
sid = subj(predmet)["id"]
study.command(conn, ana, {"cmd": "material_public", "path": "Литература/skriena.pdf", "public": False})
conn.execute("INSERT INTO lectures (subject_id, num, title, source_url, transcript) VALUES (?, '01', 'Линк', 'https://youtu.be/aaaaaaaaaaa', '[0:01] да')", (sid,))
conn.execute("INSERT INTO lectures (subject_id, num, title, file, transcript) VALUES (?, '02', 'Скриена снимка', 'x.mp4', '[0:01] тајно')", (sid,))
prva = lesson(predmet, "Рекурзија")
conn.commit()

# објавување
assert lessons_in(conn, boris) == [] and lessons_in(conn, None) == []
assert store.preview(conn, prva) == {"title": "Рекурзија", "about": "", "published": False, "author": "Ана", "shared": ["javna.pdf"], "hidden": ["skriena.pdf", "x.mp4"]}
assert not store.publish(conn, prva, "  ", "") and lessons_in(conn, None) == [], "без име не се објавува"
store.publish(conn, prva, " Рекурзија  од нула ", "За почетници")
[l] = lessons_in(conn, None)
assert (l["title"], l["author"], l["steps"], l["tasks"], l["modules"], l["mine"], l["have"]) == ("Рекурзија од нула", "Ана", 2, 1, 1, False, False)
assert lessons_in(conn, ana)[0]["mine"] and "owner_id" not in l and "email" not in l
store.publish(conn, prva, "Рекурзија од нула", "Со задачи")
[l2] = lessons_in(conn, None)
assert (l2["id"], l2["at"], l2["about"]) == (l["id"], l["at"], "Со задачи"), "уредување, не нова објава"
assert study.snapshot(conn, ana)["lesson"] == {"id": prva, "published": True, "author": None}
conn.commit()

# земање
conn.execute("UPDATE lessons SET lang = 'en' WHERE id = ?", (prva,))
conn.commit()
kaj_boris = store.take(conn, boris, l["id"])
conn.commit()
st = study.snapshot(conn, boris)
assert st["subject"]["slug"] == kaj_boris != predmet and st["lesson"]["author"] == "Ана" and st["script"]["title"] == "Рекурзија од нула" and not st["lesson"]["published"]
assert st["script"]["lang"] == "en", "копијата го задржува јазикот (гласот за читање)"
a, b = st["script"]["lessons"][0]["steps"]
assert a["explain"] == "текст" and a["page"] == 3 and a["module"] == "m.html" and a["standard"] is None and st["done"] == []
assert [v["lecture"] for v in a["video"]] == ["01"], "скриената снимка не оди"
assert [x["title"] for x in st["lectures"]] == ["Линк"]
assert b["code"]["language"] == "java" and "solution" not in b["code"]
assert study.material_path(conn, boris, "Литература/javna.pdf").read_bytes() == b"javna.pdf"
assert study.material_path(conn, boris, "Литература/skriena.pdf") is None, "скриениот материјал не се споделува"
assert [m["title"] for m in study.materials_list(conn, boris)["items"]] == ["javna"], "само материјалите од лекцијата"
assert study.module_html(conn, boris, "m.html") == "<b>1</b>"
assert lessons_in(conn, boris)[0]["have"] and store.take(conn, boris, l["id"]) == kaj_boris
conn.commit()
assert conn.execute("SELECT COUNT(*) FROM lessons WHERE author_id = ?", (ana,)).fetchone()[0] == 1, "двапати земена е една копија"

# авторот подоцна ја прави снимката 🌐 јавна: кај тој што веќе ја зел стигнува со „Отвори“ (иста копија, ист напредок)
rel, _ = study.add_material(conn, predmet, "x.mp4", lambda p: p.write_bytes(b"video"), "recording")
conn.execute("UPDATE lectures SET file = ? WHERE subject_id = ? AND num = '02'", (rel, sid))
study.command(conn, boris, {"cmd": "tick", "index": 0})
conn.commit()
assert store.take(conn, boris, l["id"]) == kaj_boris
conn.commit()
st2 = study.snapshot(conn, boris)
assert st2["lesson"]["id"] == st["lesson"]["id"] and st2["done"] == [0], "иста копија, напредокот останува"
assert [v["lecture"] for v in st2["script"]["lessons"][0]["steps"][0]["video"]] == ["01", "02"], "снимката стигна во чекорот"
assert {x["lecture"]: x["title"] for x in st2["lectures"]} == {"01": "Линк", "02": "Скриена снимка"}
assert study.lecture_path(conn, boris, "02").read_bytes() == b"video"
study.command(conn, ana, {"cmd": "material_public", "path": rel, "public": False})    # пак скриена: исечокот се трга
conn.commit()
assert store.take(conn, boris, l["id"]) == kaj_boris
conn.commit()
assert [v["lecture"] for v in study.snapshot(conn, boris)["script"]["lessons"][0]["steps"][0]["video"]] == ["01"]
conn.execute("UPDATE lectures SET file = 'x.mp4' WHERE subject_id = ? AND num = '02'", (sid,))          # назад како на почетокот
conn.execute("DELETE FROM materials WHERE subject_id IN (?, ?) AND path = ?", (sid, subj(kaj_boris)["id"], rel))
conn.execute("DELETE FROM lectures WHERE subject_id = ? AND num = '02' OR subject_id = ? AND file = ?", (subj(kaj_boris)["id"], sid, rel))
study.command(conn, boris, {"cmd": "tick", "index": 0})
conn.commit()
assert store.take(conn, ana, l["id"]) == predmet, "своја лекција не се копира"
conn.commit()

# копијата не се објавува; туѓа лекција не се допира
kopija = st["lesson"]["id"]
for f in (store.preview, store.withdraw, lambda c, i: store.publish(c, i, "Моја", "")):
    try:
        f(conn, kopija)
        raise AssertionError("копија не смее да се објави")
    except repo.Forbidden:
        pass
try:
    repo.check_owner(conn, boris, {"lesson_id": str(prva)})
    raise AssertionError("туѓа лекција")
except repo.NotFound:
    pass

# одговори: се бројат кај лекцијата на авторот, по прашање, од сите корисници
def answers():
    return [tuple(r) for r in conn.execute("SELECT lesson_id, step_idx, question, n_right, n_wrong FROM answers ORDER BY step_idx, question")]


for who, q, right in ((boris, "Што е рекурзија?", False), (boris, "Што е рекурзија?", False), (ana, "Што е рекурзија?", True), (boris, "Друго?", True)):
    study.command(conn, who, {"cmd": "answer", "index": 0, "question": q, "right": right})
for bad in ({"index": 1, "question": "чекор без модул", "right": True}, {"index": 99, "question": "x", "right": True}, {"index": 0, "question": " ", "right": True},
            {"index": 0, "question": "x", "right": "да"}, {"index": 0, "question": "x"}):
    study.command(conn, boris, {"cmd": "answer", **bad})
for result in ({"tests": [{"ok": True}, {"ok": False}]}, {"error": "не се компајлира"}):        # само првото е погрешен одговор
    coding.check = lambda task, code, r=result: r
    code_run({"step": 1, "code": "x"}, conn, boris)
assert answers() == [(prva, 0, "Друго?", 1, 0), (prva, 0, "Што е рекурзија?", 1, 2), (prva, 1, "", 0, 1)]
assert study.answer_rates(conn, study.active_lesson(conn, sid)) == {(0, "Друго?"): "100% точни (од 1)", (0, "Што е рекурзија?"): "33% точни (од 3)", (1, ""): "0% точни (од 1)"}
for who in (ana, boris):                 # ист процент кај авторот и во копијата
    assert study.snapshot(conn, who)["script"]["lessons"][0]["steps"][1]["code"]["rate"] == "0% точни (од 1)"
    assert study.snapshot(conn, who)["script"]["lessons"][0]["mistakes"] == 60, "3 погрешни од 5 одговори"
    assert study.module_html(conn, who, "m.html").startswith("<b>1</b>") and "33% " in study.module_html(conn, who, "m.html")
assert lessons_in(conn, boris)[0]["mistakes"] == 60 and store.inside(conn, lessons_in(conn, boris)[0]["id"])["lessons"][0]["mistakes"] == 60
assert study.mistake_pct([]) is None, "без одговори нема процент"
conn.execute("UPDATE steps SET module = 'm.html' WHERE lesson_id = ? AND idx = 1", (prva,))
assert '"": ' not in study.module_html(conn, ana, "m.html"), "процентот на задачата со код не оди во модулот од истиот чекор"
conn.execute("UPDATE steps SET module = NULL WHERE lesson_id = ? AND idx = 1", (prva,))
study.command(conn, boris, {"cmd": "answer", "index": 0, "question": "</script><b>", "right": True})
assert study.module_html(conn, boris, "m.html").count("</script>") == 1, "прашање не смее да излезе од скриптата"
conn.execute("DELETE FROM answers WHERE question = '</script><b>'")
store.withdraw(conn, prva)
assert study.answer_rates(conn, study.active_lesson(conn, sid)) == {} and study.module_html(conn, ana, "m.html") == "<b>1</b>", "за приватна лекција нема процент"
store.publish(conn, prva, "Рекурзија од нула", "Со задачи")
for i in range(120):
    study.command(conn, boris, {"cmd": "answer", "index": 0, "question": f"п{i}", "right": True})
assert len(answers()) == 101, "најмногу 100 прашања по чекор"

# втора лекција од истиот предмет: ист предмет кај Борис, друг модул со исто име, старата во архива со напредокот
study.command(conn, boris, {"cmd": "tick", "index": 0})
conn.execute("UPDATE lectures SET title = 'Мое' WHERE subject_id = ?", (subj(kaj_boris)["id"],))     # своето предавање 01 останува
vtora = lesson(predmet, "Низи", module="<b>2</b>")
store.publish(conn, vtora, "Низи", "")
conn.commit()
assert store.take(conn, boris, next(x["id"] for x in lessons_in(conn, boris) if x["title"] == "Низи")) == kaj_boris
conn.commit()
st = study.snapshot(conn, boris)
step = st["script"]["lessons"][0]["steps"][0]
assert st["script"]["title"] == "Низи" and [(h["title"], h["done"], h["author"]) for h in st["history"]] == [("Рекурзија од нула", 1, "Ана")]
assert study.module_html(conn, boris, "m.html") == "<b>1</b>" and study.module_html(conn, boris, step["module"]) == "<b>2</b>"
assert {x["lecture"]: x["title"] for x in st["lectures"]} == {"01": "Мое", step["video"][0]["lecture"]: "Линк"}

# повлекување и бришење кај авторот: копиите остануваат
store.withdraw(conn, prva)
conn.execute("DELETE FROM lessons WHERE id = ?", (vtora,))
conn.commit()
assert lessons_in(conn, None) == [] and store.take(conn, boris, l["id"]) is None
conn.rollback()
store.publish(conn, prva, "Пак", "")
assert lessons_in(conn, boris)[0]["have"], "повторно објавена е истата лекција"
assert len(study.snapshot(conn, boris)["history"]) == 1 and json.dumps(st, ensure_ascii=False)

# Library: цел предмет, со сите лекции (и необјавени), содржината, програмата и јавните материјали
def libs(user_id):
    return store.listing(conn, user_id)["libraries"]


study.add_material(conn, predmet, "silabus.pdf", lambda p: p.write_bytes(b"s"), "program")
program = {"title": "Силабус", "file": "Програма/silabus.pdf", "areas": []}
conn.execute("UPDATE subjects SET program = ? WHERE id = ?", (study.dumps(program), sid))
study.replace_topics(conn, sid, "Литература/javna.pdf", [{"title": "Глава 1", "page": 1, "level": 0}])
study.replace_topics(conn, sid, "Литература/skriena.pdf", [{"title": "Тајна глава", "page": 1, "level": 0}])
store.withdraw(conn, prva)
lesson(predmet, "Низи")
p = store.preview(conn, predmet, "subjects")
assert (p["title"], p["published"], p["lessons"]) == ("Структурно програмирање", False, ["Рекурзија", "Низи"])
assert p["shared"] == ["javna.pdf", "neupotrebena.pdf", "silabus.pdf"] and p["hidden"] == ["skriena.pdf", "x.mp4"]
assert libs(None) == [] and not store.publish(conn, predmet, " ", "", "subjects")
store.publish(conn, predmet, "СП од нула", "Сè за колоквиум", "subjects")
[b] = libs(boris)
assert (b["title"], b["author"], b["lessons"], b["steps"], b["files"], b["lectures"], b["mine"], b["have"]) == \
    ("СП од нула", "Ана", ["Рекурзија", "Низи"], 4, 3, 1, False, False) and libs(ana)[0]["mine"] and "owner_id" not in b
assert lessons_in(conn, None) == [], "лекциите од Library не се објавени и посебно"
assert [(s["published"], s["copied"]) for s in study.snapshot(conn, ana)["subjects"]] == [(True, False)]
x = store.inside(conn, b["id"])
assert [(l["title"], [s["title"] for p in l["parts"] for s in p["steps"]]) for l in x["lessons"]] == [("Рекурзија", ["А", "Б"]), ("Низи", ["А", "Б"])]
assert x["files"] == ["javna.pdf", "neupotrebena.pdf", "silabus.pdf"] and x["lectures"] == ["Линк"], "скриеното не се гледа"
assert "текст" not in json.dumps(x, ensure_ascii=False) and store.inside(conn, "nema") is None
conn.commit()

vera = auth.register(conn, "Вера", "vera@primer.mk", "лозинка789")
conn.commit()
kaj_vera = store.take(conn, vera, b["id"])
conn.commit()
st = study.snapshot(conn, vera)
at_ana = conn.execute("SELECT title FROM lessons WHERE subject_id = ? AND status = 'active'", (subj(predmet)["id"],)).fetchone()
want = at_ana[0] if at_ana else "Рекурзија"
assert st["subject"]["title"] == "СП од нула" and st["script"]["title"] == want and [h["title"] for h in st["history"]] == [t for t in ("Рекурзија", "Низи") if t != want], "отворена е истата лекција како кај авторот"
assert st["lesson"]["author"] == "Ана" and st["script"]["lessons"][0]["steps"][0]["standard"] == "1.1.1", "со програмата важат и стандардите"
assert st["mainFile"] == "Литература/javna.pdf" and [x[0] for x in st["toc"]] == ["Глава 1"]
assert subj(kaj_vera)["program"] == program and [m["role"] for m in study.programs(conn, subj(kaj_vera))] == ["official"]
assert {m["title"] for m in study.materials_list(conn, vera)["items"]} == {"javna", "neupotrebena", "silabus"}
assert study.material_path(conn, vera, "Литература/skriena.pdf") is None
assert not conn.execute("SELECT 1 FROM topics WHERE subject_id = ? AND title = 'Тајна глава'", (subj(kaj_vera)["id"],)).fetchone()
assert [x["title"] for x in st["lectures"]] == ["Линк"] and st["subjects"][0]["copied"]
assert libs(vera)[0]["have"] and store.take(conn, vera, b["id"]) == kaj_vera and len(study.snapshot(conn, vera)["history"]) == 1
conn.commit()
# „Отвори“ на веќе земена лекција: нејзиниот предмет и таа лекција, и кога е отворено друго
store.publish(conn, conn.execute("SELECT id FROM lessons WHERE subject_id = ? AND title = 'Низи'", (sid,)).fetchone()[0], "Низи", "")
study.create_subject(conn, vera, "Друг предмет")
conn.commit()
assert store.inside(conn, lessons_in(conn, vera)[0]["id"])["files"] == ["javna.pdf"] and lessons_in(conn, vera)[0]["have"]
assert store.take(conn, vera, lessons_in(conn, vera)[0]["id"]) == kaj_vera
conn.commit()
st = study.snapshot(conn, vera)
assert (st["subject"]["slug"], st["script"]["title"], [h["title"] for h in st["history"]]) == (kaj_vera, "Низи", ["Рекурзија"])
store.withdraw(conn, conn.execute("SELECT id FROM lessons WHERE subject_id = ? AND title = 'Низи'", (sid,)).fetchone()[0])
study.command(conn, vera, {"cmd": "archive_reopen", "id": int(st["history"][0]["archive"])})

study.command(conn, vera, {"cmd": "answer", "index": 0, "question": "Друго?", "right": True})
assert (prva, 0, "Друго?", 2, 0) in answers(), "одговорот се брои кај авторот"

# Борис веќе ја има „Рекурзија“ од истиот предмет: Library само го дополнува
conn.commit()
assert store.take(conn, boris, b["id"]) == kaj_boris
conn.commit()
assert sorted(r[0] for r in conn.execute("SELECT title FROM lessons WHERE subject_id = ?", (subj(kaj_boris)["id"],))) == ["Низи", "Низи", "Рекурзија од нула"]

try:
    store.publish(conn, kaj_vera, "Мој", "", "subjects")
    raise AssertionError("земен предмет не смее да се објави")
except repo.Forbidden:
    pass
store.withdraw(conn, predmet, "subjects")
conn.commit()
assert libs(None) == [] and store.take(conn, boris, b["id"]) is None
conn.close()
print("✅ Store: во ред")
