"""Работата на моделите: разговор, лекција, содржина, колоквиум, клуч, ривју.

Упатствата се оние од PdfCraft Study (`lesson_prompt`, `toc_prompt`, `exam_prompt`, `key_prompt`, `review_prompt`),
со една разлика: Claude работи во папката на предметот САМО ЗА ЧИТАЊЕ, а пишува во работна папка на лаптопот
(`config.WORK_DIR/<предмет>`). Оттаму серверот го внесува резултатот во базата (`ingest_*`), како `job_done`.

VEZILKA (кога ќе има клуч): разговор, клуч, ривју на усни/текстуални одговори, и лекција/колоквиум/содржина од текстот
на PDF-от (`pdftotext`), бидејќи нема алатки за читање датотеки.
"""
import json
import os
import re
import shutil
import subprocess
import time
import traceback
from pathlib import Path

from . import config, study
from .db import connect, row, rows
from .providers import JOBS, Job, extract_json, run_claude, vezilka_chat, vezilka_ready

STYLE = "(Одговарај на македонски, кирилица; формули во $…$.)"

KEY_SHAPE = ('{"tasks": [{"n": "1", "answer": "Markdown: само крајниот одговор, кратко", "solution": "Markdown: целосно '
             'решение чекор по чекор, формули во $…$", "scoring": "како се делат поените, на пр. „5 п. поставка, 10 п. '
             'пресметка, 5 п. заклучок“"}]}')

# Типови тестови: (наслов, што се бара од минатите, имиња на датотеки). Факултет и училиште (Profile → ниво).
MOCK = {
    "kol1": ("Колоквиум 1", "први колоквиуми (Колоквиум 1)", "kol1, kolokvium 1, прв колоквиум, parcijalen 1, I колоквиум"),
    "kol2": ("Колоквиум 2", "втори колоквиуми (Колоквиум 2)", "kol2, kolokvium 2, втор колоквиум, parcijalen 2, II колоквиум"),
    "final": ("Завршен испит", "завршни испити (испитни рокови)", "ispit, испит, рок, jun/јуни, sep/септември, jan/јануари, zavrshen, final"),
    "q1": ("1. тромесечие", "тестови за прво тромесечие", "тромесечие 1, прво тромесечие, tromesecje 1, I тромесечие"),
    "q2": ("2. тромесечие", "тестови за второ тромесечие", "тромесечие 2, второ тромесечие, tromesecje 2, II тромесечие"),
    "q3": ("3. тромесечие", "тестови за трето тромесечие", "тромесечие 3, трето тромесечие, tromesecje 3, III тромесечие"),
    "q4": ("4. тромесечие", "тестови за четврто тромесечие", "тромесечие 4, четврто тромесечие, tromesecje 4, IV тромесечие"),
    "sem1": ("1. полугодие", "полугодишни тестови (прво полугодие)", "полугодие 1, прво полугодие, polugodie 1, I полугодие"),
    "sem2": ("2. полугодие", "полугодишни тестови (второ полугодие)", "полугодие 2, второ полугодие, polugodie 2, II полугодие"),
    "year": ("Годишен тест", "годишни тестови (крај на учебната година)", "годишен, крај на годината, godisen, zavrsen"),
    "topics": ("Тематски тест", None, None),
}


def work_dir(subj):
    d = config.WORK_DIR / subj["slug"]
    d.mkdir(parents=True, exist_ok=True)
    return d


def scope_line(s):
    to, frm = s.get("to"), s.get("from") or 1
    return f"„{s.get('title', '')}“ (стр. {frm}–{to})" if to and to > frm else f"„{s.get('title', '')}“ (стр. {frm})"


def scopes_of(v):
    out = []
    for s in (v or [])[:40]:
        if isinstance(s, dict):
            out.append({"title": str(s.get("title") or ""), "from": int(s.get("from") or 1),
                        "to": int(s["to"]) if isinstance(s.get("to"), (int, float)) else None})
    return out


def model_for(u, kind):
    s = u["settings"]
    if kind in ("chat", "toc", "advice"):
        return s.get("chat_model") or "sonnet"
    if kind in ("lesson", "exam"):
        return s.get("lesson_model") or "opus"
    return s.get("review_model") or "opus"


# ─────────────────────────────────────────────────────────────── работна папка (наместо `.study/`)

def export_common(conn, user_id, subj, work):
    """Она што упатствата го читаат од `.study/`: историја, белешки, предавања, тековна лекција."""
    hist = study.history(conn, user_id, subj["id"])
    (work / "history.jsonl").write_text("".join(json.dumps(h, ensure_ascii=False) + "\n" for h in hist), encoding="utf-8")
    notes = work / "notes.md"
    notes.write_text(subj.get("style_rules") or "", encoding="utf-8")   # Claude може да го дополни (ЧЕКОР 4)
    lects = rows(conn.execute("SELECT num, title, file, duration, source_url, transcript FROM lectures WHERE subject_id = ? ORDER BY num",
                              (subj["id"],)))
    if lects:
        tdir = work / "transcripts"
        tdir.mkdir(exist_ok=True)
        index = {"course": subj["title"], "lectures": []}
        for l in lects:
            t = tdir / f"{l['num']}.txt"
            if l.get("transcript") and (not t.exists() or t.stat().st_size != len(l["transcript"].encode("utf-8"))):
                t.write_text(l["transcript"], encoding="utf-8")
            index["lectures"].append({"lecture": l["num"], "title": l["title"], "file": l["file"], "duration": l["duration"],
                                      "transcript": f"transcripts/{l['num']}.txt", "source": l["source_url"]})
        (work / "lectures.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    lesson = study.active_lesson(conn, subj["id"])
    cur = work / "lesson.json"
    if lesson:
        cur.write_text(json.dumps(study.load_script(conn, lesson), ensure_ascii=False, indent=1), encoding="utf-8")
    elif cur.exists():
        cur.unlink()
    (work / "modules").mkdir(exist_ok=True)
    return subj.get("style_rules") or ""


def export_lessons(conn, subj, work):
    d = work / "lessons"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir()
    for l in rows(conn.execute("SELECT * FROM lessons WHERE subject_id = ?", (subj["id"],))):
        (d / f"{l['id']}.json").write_text(json.dumps(study.load_script(conn, l), ensure_ascii=False), encoding="utf-8")


def export_exam(conn, user_id, subj, t, work, answers=False):
    d = work / "exams" / t["ext_id"]
    d.mkdir(parents=True, exist_ok=True)
    a = study.last_attempt(conn, t["id"], user_id)
    (d / "exam.json").write_text(json.dumps(study.paper(t, a), ensure_ascii=False, indent=1), encoding="utf-8")
    key = d / "key.json"
    if t.get("answer_key"):
        key.write_text(json.dumps({"tasks": t["answer_key"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    elif key.exists():
        key.unlink()
    if answers:
        ad = d / "answers"
        shutil.rmtree(ad, ignore_errors=True)
        ad.mkdir()
        for name in study.answer_names(subj, t["ext_id"], a):
            p = study.answer_file(subj, t["ext_id"], name)
            if p:
                shutil.copy(p, ad / name)
        if a and a.get("answers"):
            (d / "answers.json").write_text(json.dumps(a["answers"], ensure_ascii=False, indent=1), encoding="utf-8")
    return d


# ─────────────────────────────────────────────────────────────── упатства (од study_ui.rs)

def lesson_prompt(folder, work, current_file, scopes, level):
    if not scopes:
        what = "Напиши ја СЛЕДНАТА скрипта за учење: продолжи таму каде што застанав."
    elif len(scopes) == 1:
        what = f"Направи ИНТЕРАКТИВНА ЛЕКЦИЈА САМО за делот {scope_line(scopes[0])} од \"{current_file}\"."
    else:
        what = (f"Направи ЕДНА ИНТЕРАКТИВНА ЛЕКЦИЈА што ги опфаќа САМО овие избрани делови од \"{current_file}\", заедно:\n"
                + "\n".join(f"- {scope_line(s)}" for s in scopes) +
                "\nГи избрав затоа што ми се битни — не додавај други делови. Сите поважни работи од секој избран дел мора да влезат "
                "(дефиниции, теореми, докази и типични испитни задачи); неважното прескокни го. Ако има многу, распореди ги во 3–4 лекции "
                "по логичен редослед (не мора по редот на изборот) и поврзи ги каде што се надоврзуваат.")
    audience = {"faculty": "", "high": " Ученикот е во СРЕДНО училиште: јазик и тежина за тоа ниво.",
                "primary": " Ученикот е во ОСНОВНО училиште: едноставен јазик, многу примери, кратки чекори."}.get(level, "")
    return f"""Ти си мојот тутор и подготвуваш материјал за испит.{audience} Работната папка е папката на ПРЕДМЕТОТ: {folder}
Таа има подпапки (предавања, вежби, збирки, минати испити и колоквиуми...). Главен фајл (релативно на папката): "{current_file}".
Папката на предметот е САМО ЗА ЧИТАЊЕ. Сè што пишуваш оди во работната папка на апликацијата: {work}

ЗАДАЧА: {what} Запиши ја во `{work}/lesson.json` (замени ја постоечката). Не брзај: подобро е да трае подолго (и до пола час) и да биде одлично.

ЧЕКОР 1 — Запознај го предметот:
- Glob `**/*` низ ЦЕЛАТА папка на предметот и сите подпапки. Најди ги предавањата, вежбите, збирките и МИНАТИТЕ ИСПИТИ И КОЛОКВИУМИ (имиња како испит, ispit, колоквиум, kolokvium, kol1, exam, рок, јуни, септември…).
- Прочитај `{work}/history.jsonl` (што е изучено), `{work}/lesson.json` ако постои (тековната скрипта) и `{work}/notes.md` (мои позадински белешки). Не повторувај.
- PDF-овите читај ги со Read (по страници) или со PdfCraft MCP ако го има (`doc_open`, `text_extract`, `page_render` за формули и слики).

ЧЕКОР 2 — Анализа на испитите (детално):
- Помини ги сите минати испити/колоквиуми. За секоја тема од лекцијата изброј колку пати се појавила, во каков облик (теорија, доказ, задача со табела…), и запиши точно каде (фајл + страница + бр. на задача).
- Во `exam_summary` напиши 3–8 кратки реда: што паѓа најчесто, бодови ако се гледаат, типични формати.

ЧЕКОР 3 — Скриптата: МАКСИМУМ 3–4 лекции, секоја со 4–12 чекори, по редослед на учење. Секоја дефиниција, теорема, доказ и задача е посебен чекор (тоа се моите checkpoints). Секој чекор:
- `page` (1-базирано), `file` = патека РЕЛАТИВНО на папката на предметот (или null за главниот фајл), `kind` = definition|theorem|proof|example|exercise|note|highlight; `rects` = [];
- `note` = 1–3 реченици за картичката (што е, на што да внимавам);
- `explain` = ДЕТАЛНО објаснување, Markdown со формули во $…$ и $$…$$: интуиција, формално, зошто важи / скица на доказ, решен пример, типична грешка, како се бара на испит;
- `exam` = {{"count": колку пати на испит, "note": како се бара, "refs": [{{"label": "Колоквиум 1, 2024 — зад. 3", "file": "Ispiti/kol1-2024.pdf", "page": 1}}]}} (изостави ако не паѓа);
- `links` = поврзани задачи и дефиниции од СИТЕ подпапки (file релативно на папката на предметот + page);
- `module` (за 2–5 клучни чекори) = име на фајл во `{work}/modules/` каде што ќе напишеш ИНТЕРАКТИВЕН МОДУЛ: самостојна HTML страница (вграден CSS/JS, без надворешни ресурси освен по потреба cdn.jsdelivr.net), анимација или интерактивна симулација (лизгачи, Венови дијаграми, графици, чекор-по-чекор доказ, мини-квиз со фидбек). Темна позадина, читлив, на македонски.

ЧЕКОР 3б — СНИМКИ ОД ПРЕДАВАЊАТА: ако постои `{work}/lectures.json`, прочитај го и транскриптите во `{work}/transcripts/NN.txt` (редови `[мм:сс] текст`; транскрипцијата е автоматска и греши кај формули). За секој чекор најди каде професорот го објаснува или решава и додај `video` = 1–2 исечоци `{{"lecture": "05", "start": секунди, "end": секунди, "label": "што објаснува таму"}}` (почни 5–10 с пред објаснувањето, траење обично 2–10 мин). Ако на предавањето кажал нешто важно што го нема во скриптата (пример, совет за испит), стави го во `explain` под „Од предавањата“.

ЧЕКОР 4 — Ажурирај го `{work}/notes.md` со најважните позадински факти (кратко, кумулативно).

Формат на `{work}/lesson.json` (само валиден JSON):
{{"title": "...", "background": ["..."], "exam_summary": ["..."], "lessons": [{{"title": "...", "background": ["..."], "steps": [{{"title": "...", "kind": "theorem", "file": null, "page": 34, "rects": [], "note": "...", "explain": "...", "module": "unija.html", "video": [{{"lecture": "03", "start": 1520, "end": 1890, "label": "..."}}], "exam": {{"count": 4, "note": "...", "refs": []}}, "links": [{{"label": "Задача 2.4", "file": "Vezbi/zbirka.pdf", "page": 12}}]}}]}}]}}

Сè на македонски (кирилица). Не менувај ништо во папката на предметот. На крај одговори со една реченица: што опфаќа скриптата."""


def toc_prompt(work, current_file):
    return (f"Папката на предметот е САМО ЗА ЧИТАЊЕ; пишуваш во {work}. "
            f"Документот \"{current_file}\" (релативно на оваа папка) нема содржина (bookmarks). Прочитај го (Read, по страници, "
            f"или PdfCraft MCP: `doc_open`, `text_extract`) и напиши `{work}/toc.json`: JSON листа од поглавја и потпоглавја, "
            '`[{"title": "2.3 Условна веројатност", "page": 41, "level": 1}]` (page 1-базирано како во PDF-от, level 0 = поглавје, '
            "1 = дел, 2 = потдел). Не менувај ништо во папката на предметот. Одговори со една реченица.")


ORAL_RULES = """
УСНО ИСПРАШУВАЊЕ: ова е тест што се одговара СО ЗБОРУВАЊЕ. Прашањата се читаат на глас, а одговорите се снимаат и автоматски се претвораат во текст.
- 6–10 прашања: дефиниции, теореми (искази и идеја на доказот), објаснувања „зошто“ и „кога се користи“, и кратки пресметки што се прават во глава.
- Секое прашање е кратко и јасно за читање на глас: без табели, без долги формули; ако треба формула, нека е едноставна.
- `points` по прашање (збир 100), `like` = од каде е прашањето."""


def exam_prompt(folder, work, ext_id, kind, topics, topic, lesson_title, level, oral):
    label, which, names = MOCK.get(kind, MOCK["topics"])
    parts = [f"- {scope_line(s)}" for s in topics] + ([f"- {topic}"] if topic else [])
    if names:
        rules = (f"ТИП: {which}, како во минатите години.\n"
                 f"1. Најди ги СИТЕ минати {which} во папката и подпапките (Glob `**/*`; имиња/наслови како {names}). Прочитај ги (Read или PdfCraft MCP, и `page_render` за формули/табели).\n"
                 "2. Анализирај го ФОРМАТОТ: колку задачи, по кој редослед, теорија наспроти задачи, какви задачи на која позиција, бодување, траење.\n"
                 "3. Новиот тест мора да има ИСТ или многу сличен формат. Секоја задача мора да биде ИСТА или МНОГУ СЛИЧНА на задача што паѓала на таа позиција "
                 "(иста поставка и метод; смени ги само бројките/контекстот, или земи ја истата задача ако е типична). Во полето `like` запиши на која минатa задача личи "
                 "(на пр. „Колоквиум 1, 2023, зад. 2“)."
                 + (f"\nОграничи се на темите:\n" + "\n".join(parts) if parts else ""))
    else:
        what = "\n".join(parts) if parts else (
            f"- материјалот изучен досега (`{work}/history.jsonl`; тековна скрипта: „{lesson_title}“)" if lesson_title
            else f"- материјалот изучен досега (`{work}/history.jsonl`)")
        rules = (f"ТИП: ТЕМАТСКИ ТЕСТ за:\n{what}\n"
                 "1. Задачите земи ги од ЗБИРКИТЕ, вежбите и материјалите во папката и подпапките (Glob `**/*`), за точно овие теми.\n"
                 "2. Прочитај ги и минатите испити и колоквиуми: задачите и теориските прашања нека бидат како тие што ПАЃААТ на испит (тип, тежина, формулација) — без тривијални или „глупи“ прашања.\n"
                 "3. Теориски прашања може да има (дефиниција, теорема, доказ, објаснување), во стилот на тие од минатите испити.\n"
                 "4. Во полето `like` запиши од каде е задачата или на што личи (на пр. „Збирка, зад. 3.14“ или „како Испит јуни 2024, зад. 1“).")
    school = "" if level == "faculty" else "\nУченикот е во " + ("СРЕДНО" if level == "high" else "ОСНОВНО") + " училиште: тежина и јазик за тоа ниво."
    return f"""Состави СИМУЛАЦИЈА НА ТЕСТ по предметот во оваа папка ({folder}). Папката е САМО ЗА ЧИТАЊЕ; пишуваш во {work}.{school}

{rules}
{ORAL_RULES if oral else ""}
БОДОВИ: тестот е ВКУПНО ТОЧНО 100 поени (`max_points`: 100); распредели ги по задачите (збирот на `points` = 100), пропорционално како на вистинските тестови. Траење (`duration_min`) како на вистинските{" (за усно: 15–25 мин)" if oral else ""}.

Запиши го во `{work}/exams/{ext_id}/exam.json` (фајлот постои; задржи го `id`):
{{"id": "{ext_id}", "title": "{label}{" — усно" if oral else ""} — симулација (…теми…)", "kind": "mock", "duration_min": 90, "max_points": 100, "tasks": [{{"n": "1", "text": "Markdown со формули во $…$, со сите податоци", "points": 20, "like": "Колоквиум 1, 2023, зад. 2"}}]}}
Задачите на македонски (кирилица), јасно формулирани. Без решенија во `exam.json`.

КЛУЧ: реши ја секоја задача целосно и провери ги пресметките (ако задача нема чисто решение, поправи ја задачата). Клучот запиши го одделно, во `{work}/exams/{ext_id}/key.json`:
{KEY_SHAPE}
Одговори со една реченица."""


def key_prompt(folder, work, ext_id, t):
    if t.get("source"):
        what = f"минатиот испит `{t['source']}` (во папката на предметот; прочитај го целиот со Read или PdfCraft MCP; `page_render` за формули, табели и слики)"
        extra = (" Бидејќи тестот е PDF, за секоја задача додај ги и `\"text\"` (целиот текст на задачата, Markdown) и `\"points\"` "
                 "(поените, ако се дадени), за клучот да се чита и без тестот.")
    else:
        what, extra = f"симулацијата во `{work}/exams/{ext_id}/exam.json`", ""
    return f"""Состави КЛУЧ СО РЕШЕНИЈА за {what}, по предметот во оваа папка ({folder}). Папката е САМО ЗА ЧИТАЊЕ; пишуваш во {work}.

1. Ако во папката или подпапките има официјални решенија или шема за бодување за овој или сличен тест (Glob `**/*`), користи ги.
2. Реши ја СЕКОЈА задача целосно, чекор по чекор, со методите и ознаките од предавањата и збирките во папката. Провери ги пресметките двапати; за теориски прашања напиши што точно се бара за сите поени.
3. Бодување како на испитите од папката: колку поени носи секој дел од решението.

Запиши `{work}/exams/{ext_id}/key.json` (само валиден JSON, македонски/кирилица, формули во $…$; `n` исто како во тестот):
{KEY_SHAPE}{extra}
Не го менувај `exam.json`. Одговори со една реченица."""


def review_prompt(folder, work, ext_id, t, attempt, level, oral):
    what = f"минатиот испит `{t['source']}` (во папката на предметот; прочитај го)" if t.get("source") else f"симулацијата во `{work}/exams/{ext_id}/exam.json`"
    spent = f" Решавал {attempt['spent_min']} минути (од {t.get('duration_min') or 90} предвидени)." if attempt and attempt.get("spent_min") is not None else ""
    if oral:
        answers = (f"Ова беше УСНО испрашување. Неговите одговори се во `{work}/exams/{ext_id}/answers.json` (`[{{\"n\": \"1\", \"transcript\": \"…\"}}]`): "
                   "автоматски препознаен говор, па може да има грешки кај формулите и стручните зборови — не казнувај ги ако е јасно што мислел; "
                   "бодувај ја содржината (точност, комплетност, разбирање), не правописот.")
    else:
        answers = (f"Неговите решенија се во `{work}/exams/{ext_id}/answers/` (слики од рачно пишување или PDF — прочитај ги сите со Read, внимателно)."
                   + (f" Има и текстуални одговори во `{work}/exams/{ext_id}/answers.json`." if attempt and attempt.get("answers") else ""))
    grade = "оценка (5–10)" if level == "faculty" else "оценка (1–5)"
    return f"""Ти си строг, но фер асистент што прегледува тест по предметот во оваа папка ({folder}). Папката е САМО ЗА ЧИТАЊЕ; пишуваш во {work}.
Студентот го решаваше {what}.{spent} {answers}

1. БОДУВАЊЕ ОД 100: тестот е вкупно 100 поени. Ако задачите имаат `points`, користи ги; ако е минат испит со друга скала, претвори ја на 100 (пропорционално). Ако постои клуч `{work}/exams/{ext_id}/key.json` (решенија и бодување), бодувај според него, но провери го. Ако во папката има решенија или шема за бодување на тој или сличен испит, користи ја. Инаку бодувај како на испитите: делумни поени за точен пристап, ништо за точен резултат без постапка. `score` = збир на поените по задачи, `max` = 100.
2. За СЕКОЈА задача: што напишал/кажал студентот (препиши го накратко), дали е точно, каде точно згрешил (концепт / пресметка / запис / недовршено), колку поени добива од колку и зошто, и ЦЕЛОСНО точно решение чекор по чекор.
3. Поврзи ги грешките со материјалот: страници во PDF-овите од папката, чекори од лекциите (`{work}/lessons/*.json`) и делови од предавањата (`{work}/lectures.json`, `{work}/transcripts/`).
4. Вкупно: поени, максимум, проценета {grade}, кратко резиме, силни страни и слаби теми.

Запиши `{work}/exams/{ext_id}/review.json` (само валиден JSON, македонски/кирилица, формули во $…$):
{{"title": "...", "score": 62, "max": 100, "grade": "7", "time_min": 85, "summary": "Markdown", "strengths": ["..."],
 "tasks": [{{"n": "1", "title": "...", "points": 12, "max": 20, "verdict": "точно|делумно|неточно|не е решено", "your_answer": "Markdown", "mistakes": ["..."], "correct": "Markdown: целосно решение", "advice": "...", "links": [{{"label": "...", "file": "релативна/патека.pdf", "page": 3}}], "video": [{{"lecture": "05", "start": 1200, "end": 1500, "label": "..."}}]}}],
 "weak": [{{"title": "Баесова формула", "kind": "theorem", "note": "кратко", "explain": "Markdown: објаснување за повторување", "file": "…pdf", "page": 41}}]}}
Одговори со една реченица: колку поени и главната слабост."""


# ─────────────────────────────────────────────────────────────── почеток на задача (од study.command)

def _info(ctx):
    return {"user": ctx.uid, "subject": ctx.subj["id"], "slug": ctx.subj["slug"], "folder": ctx.subj.get("folder") or "",
            "main": ctx.subj.get("main_file") or "", "level": ctx.u.get("level") or "faculty",
            "provider": ctx.u.get("provider") or config.DEFAULT_PROVIDER}


def start(ctx, cmd):
    """Команда од прозорецот → задача во позадина. True ако е почната."""
    name = cmd.get("cmd")
    if JOBS.busy(ctx.uid):
        study.set_status(ctx.uid, "Веќе работам на нешто; почекај да заврши или стопирај со ■.")
        return False
    if name in ("ask", "quick"):
        return start_chat(ctx, cmd)
    if name == "lesson":
        scopes = scopes_of(cmd.get("scopes")) + scopes_of([cmd["scope"]] if isinstance(cmd.get("scope"), dict) else [])
        return start_lesson(ctx, scopes)
    if name == "toc":
        return start_toc(ctx)
    if name == "exam_mock":
        return start_exam(ctx, cmd)
    if name in ("exam_review", "exam_submit"):
        return start_review(ctx, cmd.get("id"))
    if name == "exam_key":
        return start_key(ctx, cmd.get("id"))
    if name == "job_continue":
        return continue_job(ctx)
    return False


def _launch(ctx, kind, runner, exam=None, data=None, status=None):
    job = Job(ctx.uid, ctx.subj["id"], kind, exam=exam)
    job.data = dict(_info(ctx), **(data or {}))
    job.data["model"] = model_for(ctx.u, kind)
    if status:
        study.set_status(ctx.uid, status)        # пред почетокот: брза задача го заменува со својот резултат

    def safe(j):
        try:
            runner(j)
        except Exception as e:                    # noqa: BLE001 — грешката оди во лентата горе, не во празно
            traceback.print_exc()
            _finish(j, "", f"Грешка: {e}")
    return JOBS.start(job, safe)


def start_lesson(ctx, scopes):
    work = work_dir(ctx.subj)
    notes_mtime = export_common(ctx.conn, ctx.uid, ctx.subj, work)
    current = ctx.subj.get("main_file") or ""
    status = ("Се прави следната лекција… Додека чекаш, решавај задачи." if not scopes else
              f"Се прави интерактивна лекција за „{scopes[0]['title']}“…" if len(scopes) == 1 else
              f"Се прави лекција за {len(scopes)} избрани делови…")
    data = {"work": str(work), "scopes": scopes, "current": current, "notes_before": notes_mtime,
            "prompt": lesson_prompt(ctx.subj.get("folder"), work, current, scopes, ctx.u.get("level"))}
    return _launch(ctx, "lesson", run_lesson, data=data, status=status)


def start_toc(ctx):
    work = work_dir(ctx.subj)
    current = ctx.subj.get("main_file") or ""
    if not current:
        study.set_status(ctx.uid, "Предметот нема главен PDF за содржина.")
        return False
    data = {"work": str(work), "current": current, "prompt": toc_prompt(work, current)}
    return _launch(ctx, "toc", run_toc, data=data, status="Се прави содржина на документот…")


def start_exam(ctx, cmd):
    if (ctx.u.get("provider") or config.DEFAULT_PROVIDER) == "vezilka" and not vezilka_ready():
        study.set_status(ctx.uid, "⚠ " + vezilka_chat([], None)[1])
        return False
    kind = cmd.get("type") if cmd.get("type") in MOCK else "topics"
    oral = bool(cmd.get("oral"))
    topics = scopes_of(cmd.get("topics"))
    topic = (cmd.get("topic") or "").strip()[:300]
    ext = study.unique_exam_id(ctx.conn, ctx.subj["id"])
    label = MOCK[kind][0]
    ctx.conn.execute("INSERT INTO tests (subject_id, ext_id, title, kind, mode, duration_min, max_points, tasks, created_at)"
                     " VALUES (?, ?, ?, 'mock', ?, ?, 100, '[]', ?)",
                     (ctx.subj["id"], ext, f"{label}{' — усно' if oral else ''} — симулација", "oral" if oral else "written",
                      20 if oral else 90, study.now()))
    ctx.conn.commit()
    work = work_dir(ctx.subj)
    export_common(ctx.conn, ctx.uid, ctx.subj, work)
    t = study.exam_row(ctx.conn, ctx.subj["id"], ext)
    export_exam(ctx.conn, ctx.uid, ctx.subj, t, work)
    data = {"work": str(work), "kind": kind, "topics": topics, "topic": topic, "oral": oral,
            "prompt": exam_prompt(ctx.subj.get("folder"), work, ext, kind, topics, topic,
                                  ctx.script["title"] if ctx.script else None, ctx.u.get("level"), oral)}
    return _launch(ctx, "exam", run_exam, exam=ext, data=data,
                   status=("Се составува усно испрашување…" if oral else "Се составува колоквиум од минатите испити…"))


def start_key(ctx, ext):
    t = study.exam_row(ctx.conn, ctx.subj["id"], ext)
    if not t:
        return False
    work = work_dir(ctx.subj)
    export_exam(ctx.conn, ctx.uid, ctx.subj, t, work)
    data = {"work": str(work), "prompt": key_prompt(ctx.subj.get("folder"), work, ext, t)}
    return _launch(ctx, "key", run_key, exam=ext, data=data, status="Се пишува клучот со решенија…")


def start_review(ctx, ext):
    t = study.exam_row(ctx.conn, ctx.subj["id"], ext)
    a = study.last_attempt(ctx.conn, t["id"], ctx.uid) if t else None
    if not t or not a:
        return False
    work = work_dir(ctx.subj)
    export_common(ctx.conn, ctx.uid, ctx.subj, work)
    export_lessons(ctx.conn, ctx.subj, work)
    d = export_exam(ctx.conn, ctx.uid, ctx.subj, t, work, answers=True)
    (d / "review.json").unlink(missing_ok=True)
    oral = t.get("mode") == "oral"
    data = {"work": str(work), "attempt": a["id"], "oral": oral,
            "prompt": review_prompt(ctx.subj.get("folder"), work, ext, t, a, ctx.u.get("level"), oral)}
    return _launch(ctx, "review", run_review, exam=ext, data=data, status="Се прегледуваат решенијата…")


def continue_job(ctx):
    p = JOBS.paused.get(ctx.uid)
    if not p or p["subject_id"] != ctx.subj["id"]:
        return False
    data = dict(p["data"])
    data["prompt"] = ("Те прекинав. Продолжи ја претходната задача точно од каде што застана и заврши ја, според истите упатства "
                      "(запиши ги фајловите што се бараат).")
    data["resume"] = p["session"]
    runner = {"lesson": run_lesson, "toc": run_toc, "exam": run_exam, "key": run_key, "review": run_review}.get(p["kind"])
    if not runner:
        return False
    JOBS.paused.pop(ctx.uid, None)
    study.set_status(ctx.uid, "Продолжувам од каде што застана…")
    job = Job(ctx.uid, ctx.subj["id"], p["kind"], exam=p.get("exam"))
    job.data = data
    job.session = p["session"]

    def safe(j):
        try:
            runner(j)
        except Exception as e:                    # noqa: BLE001
            traceback.print_exc()
            _finish(j, "", f"Грешка: {e}")
    return JOBS.start(job, safe)


# ─────────────────────────────────────────────────────────────── извршување

def _claude(job, write=True):
    d = job.data
    folder = d.get("folder") or None
    return run_claude(job, d["prompt"], cwd=folder, model=d.get("model"), resume=d.get("resume"), write=write,
                      add_dirs=[d["work"]] if write else [], deny_write=[folder] if folder else [], mcp_root=folder,
                      work=d.get("work"))


def _finish(job, status, error=None):
    if error:
        if job.stopped:
            JOBS.pause(job)
            status = "Запрено. „▶ Продолжи“ продолжува од каде што застана." if job.session else f"Запрено ({error})."
        else:
            status = f"⚠ {error}"
    study.set_status(job.user_id, status)


def _read_json(path, since):
    p = Path(path)
    if not p.exists() or p.stat().st_mtime < since - 2:
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return None


def pdf_text(folder, rel, first=1, last=None, limit=20000):
    """Текст од PDF (`pdftotext`), за VEZILKA, која не може сама да ги чита датотеките."""
    exe = shutil.which("pdftotext")
    path = Path(folder or "") / (rel or "")
    if not exe or not path.is_file():
        return ""
    args = [exe, "-layout", "-f", str(max(1, first))]
    if last:
        args += ["-l", str(last)]
    try:
        out = subprocess.run(args + [str(path), "-"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return re.sub(r"[ \t]+", " ", out)[:limit]


def _vezilka_json(job, system, prompt):
    text, err = vezilka_chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}], job, max_tokens=8000)
    if err:
        return None, err
    data = extract_json(text)
    return (data, None) if data is not None else (None, "VEZILKA не врати валиден JSON.")


SYSTEM_JSON = "Ти си асистент за учење на македонски јазик (кирилица). Одговараш САМО со валиден JSON, без друг текст."


def run_lesson(job):
    d = job.data
    if d["provider"] == "vezilka" and not vezilka_ready():
        return _finish(job, "", vezilka_chat([], None)[1])
    work = Path(d["work"])
    started = time.time()
    if d["provider"] == "vezilka" and not d.get("resume"):
        scopes = d["scopes"] or _next_scope(job)
        text = "\n\n".join(pdf_text(d["folder"], d["current"], s["from"], s.get("to") or s["from"] + 8, 12000) for s in scopes[:3])
        if not text.strip():
            return _finish(job, "", "Не можам да го прочитам PDF-от за VEZILKA (pdftotext).")
        data, err = _vezilka_json(job, SYSTEM_JSON,
                                  "Направи интерактивна лекција за испит од овој материјал"
                                  + (f" ({', '.join(scope_line(s) for s in scopes)})" if scopes else "") +
                                  f" од \"{d['current']}\". 2–3 лекции, секоја 4–8 чекори (дефиниции, теореми, примери, задачи). "
                                  'Формат: {"title": "...", "background": ["..."], "exam_summary": [], "lessons": [{"title": "...", "background": [], '
                                  '"steps": [{"title": "...", "kind": "definition|theorem|proof|example|exercise|note", "file": null, "page": 12, '
                                  '"note": "1–2 реченици", "explain": "Markdown со $…$: интуиција, формално, пример, типична грешка"}]}]}\n\n'
                                  f"МАТЕРИЈАЛ:\n{text}")
        if err:
            return _finish(job, "", err)
        (work / "lesson.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        reply = "Лекцијата е подготвена (VEZILKA)."
    else:
        reply, _, err = _claude(job)
        if err:
            return _finish(job, "", err)
    conn = connect()
    try:
        ok = ingest_lesson(conn, job, started)
        conn.commit()
    finally:
        conn.close()
    _finish(job, reply if ok else f"Не е напишана валидна лекција: {reply}")


def _next_scope(job):
    """Следниот дел од содржината што уште нема лекција (за VEZILKA, која не ја чита историјата сама)."""
    conn = connect()
    try:
        for t in rows(conn.execute(
                "SELECT t.id, t.title, t.page, t.page_end FROM topics t WHERE t.subject_id = ? AND t.file = ? AND t.level <= 1"
                " AND NOT EXISTS (SELECT 1 FROM steps s JOIN lessons l ON l.id = s.lesson_id WHERE s.topic_id = t.id)"
                " ORDER BY t.ord LIMIT 1", (job.subject_id, job.data["current"]))):
            return [{"title": t["title"], "from": t["page"] or 1, "to": t["page_end"]}]
    finally:
        conn.close()
    return [{"title": "почеток", "from": 1, "to": 10}]


def ingest_lesson(conn, job, started):
    d = job.data
    work = Path(d["work"])
    data = _read_json(work / "lesson.json", started)
    if not isinstance(data, dict) or not any((l.get("steps") for l in data.get("lessons") or [] if isinstance(l, dict))):
        return False
    subj = row(conn.execute("SELECT * FROM subjects WHERE id = ?", (job.subject_id,)).fetchone())
    old = study.active_lesson(conn, subj["id"])
    if old:
        done = conn.execute("SELECT COUNT(*) FROM progress WHERE user_id = ? AND lesson_id = ?", (job.user_id, old["id"])).fetchone()[0]
        conn.execute("UPDATE lessons SET status = 'archived', finished_at = ?, complete = ? WHERE id = ?",
                     (study.now(), 1 if done >= old["total_steps"] else 0, old["id"]))
    lid = insert_lesson(conn, subj, data, d.get("current") or subj.get("main_file"), origin=f"job:{job.kind}:{int(started)}")
    for f in sorted((work / "modules").glob("*.html")):
        if f.stat().st_mtime >= started - 2:
            html = f.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
            conn.execute("INSERT OR REPLACE INTO modules (subject_id, name, title, html) VALUES (?, ?, ?, ?)",
                         (subj["id"], f.name, m.group(1).strip() if m else None, html))
    notes = work / "notes.md"
    if notes.exists():
        text = notes.read_text(encoding="utf-8")
        if text.strip() and text != (d.get("notes_before") or ""):
            conn.execute("UPDATE subjects SET style_rules = ? WHERE id = ?", (text, subj["id"]))
    conn.execute("UPDATE users SET study_active = 1 WHERE id = ?", (job.user_id,))
    return lid


def insert_lesson(conn, subj, data, main_file, origin):
    parts, steps = [], []
    for p in data.get("lessons") or []:
        if not isinstance(p, dict):
            continue
        parts.append({"title": str(p.get("title") or ""), "background": p.get("background") or []})
        for s in p.get("steps") or []:
            if isinstance(s, dict):
                steps.append((len(parts) - 1, s))
    cur = conn.execute(
        "INSERT INTO lessons (subject_id, title, status, origin, background, exam_summary, parts, total_steps, complete, cursor, created_at)"
        " VALUES (?, ?, 'active', ?, ?, ?, ?, ?, 0, ?, ?)",
        (subj["id"], str(data.get("title") or "Лекција"), origin, study.dumps(data.get("background") or []),
         study.dumps(data.get("exam_summary") or []), study.dumps(parts), len(steps),
         study.dumps({"lesson": 0, "step": 0}), study.now()))
    lid = cur.lastrowid
    for idx, (part, s) in enumerate(steps):
        file = s.get("file") or main_file
        try:
            page = int(s.get("page") or 1)
        except (TypeError, ValueError):
            page = 1
        conn.execute(
            "INSERT INTO steps (lesson_id, idx, part, title, kind, file, page, note, explain, links, module, video, exam, topic_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (lid, idx, part, str(s.get("title") or f"Чекор {idx + 1}"), s.get("kind"), file, page, s.get("note"), s.get("explain"),
             study.dumps(s.get("links") or []), s.get("module"), study.dumps(s.get("video") or []), study.dumps(s.get("exam")),
             study.topic_for(conn, subj["id"], file, page)))
    study.update_topic_exam_counts(conn, subj["id"])
    return lid


def run_toc(job):
    d = job.data
    if d["provider"] == "vezilka" and not vezilka_ready():
        return _finish(job, "", vezilka_chat([], None)[1])
    work = Path(d["work"])
    started = time.time()
    if d["provider"] == "vezilka" and not d.get("resume"):
        text = pdf_text(d["folder"], d["current"], 1, 20, 15000)
        data, err = _vezilka_json(job, SYSTEM_JSON, 'Ова се првите страници од документ. Направи содржина: [{"title": "2.3 ...", "page": 41, "level": 1}] '
                                  f"(page како во PDF-от, level 0 = поглавје, 1 = дел).\n\n{text}") if text else (None, "pdftotext не го прочита PDF-от.")
        if err:
            return _finish(job, "", err)
        (work / "toc.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        reply = "Содржината е направена (VEZILKA)."
    else:
        reply, _, err = _claude(job)
        if err:
            return _finish(job, "", err)
    data = _read_json(work / "toc.json", started)
    if not isinstance(data, list) or not data:
        return _finish(job, f"Не е напишана содржина: {reply}")
    conn = connect()
    try:
        study.replace_topics(conn, job.subject_id, d["current"], data)
        conn.commit()
    finally:
        conn.close()
    _finish(job, reply)


def run_exam(job):
    try:
        _run_exam(job)
    finally:                                      # неуспешна симулација без задачи не останува во листата
        conn = connect()
        try:
            conn.execute("DELETE FROM tests WHERE subject_id = ? AND ext_id = ? AND (tasks IS NULL OR tasks = '[]')"
                         " AND NOT EXISTS (SELECT 1 FROM attempts a WHERE a.test_id = tests.id)", (job.subject_id, job.exam))
            conn.commit()
        finally:
            conn.close()


def _run_exam(job):
    d = job.data
    if d["provider"] == "vezilka" and not vezilka_ready():
        return _finish(job, "", vezilka_chat([], None)[1])
    work = Path(d["work"])
    started = time.time()
    ed = work / "exams" / job.exam
    if d["provider"] == "vezilka" and not d.get("resume"):
        conn = connect()
        try:
            past = [r[0] for r in conn.execute("SELECT path FROM materials WHERE subject_id = ? AND kind = 'test' ORDER BY path",
                                               (job.subject_id,))][:3]
        finally:
            conn.close()
        ctx_text = "\n\n".join(f"=== {p} ===\n" + pdf_text(d["folder"], p, 1, 4, 5000) for p in past)
        label = MOCK[d["kind"]][0]
        data, err = _vezilka_json(job, SYSTEM_JSON,
                                  f"Состави тест „{label}“ од 100 поени" + (" за УСНО испрашување (кратки прашања за на глас)" if d["oral"] else "")
                                  + (f", теми: {', '.join(scope_line(s) for s in d['topics'])}" if d["topics"] else "")
                                  + (f", {d['topic']}" if d["topic"] else "") + ", во стилот на минатите тестови подолу. "
                                  'Одговори со {"exam": {"title": "...", "duration_min": 90, "max_points": 100, "tasks": [{"n": "1", "text": "Markdown", "points": 20, "like": "..."}]}, '
                                  f'"key": {KEY_SHAPE}}}\n\nМИНАТИ ТЕСТОВИ:\n{ctx_text}')
        if err:
            return _finish(job, "", err)
        ed.mkdir(parents=True, exist_ok=True)
        (ed / "exam.json").write_text(json.dumps(dict(data.get("exam") or {}, id=job.exam), ensure_ascii=False), encoding="utf-8")
        if data.get("key"):
            (ed / "key.json").write_text(json.dumps(data["key"], ensure_ascii=False), encoding="utf-8")
        reply = "ok"
    else:
        reply, _, err = _claude(job)
        if err:
            return _finish(job, "", err)
    exam = _read_json(ed / "exam.json", started)
    key = _read_json(ed / "key.json", started)
    if not isinstance(exam, dict) or not exam.get("tasks"):
        return _finish(job, f"Не е составен колоквиум: {reply}")
    conn = connect()
    try:
        conn.execute("UPDATE tests SET title = ?, duration_min = ?, max_points = ?, tasks = ?, answer_key = COALESCE(?, answer_key)"
                     " WHERE subject_id = ? AND ext_id = ?",
                     (exam.get("title") or "Колоквиум", int(exam.get("duration_min") or 90), float(exam.get("max_points") or 100),
                      study.dumps(exam["tasks"]), study.dumps(key.get("tasks")) if isinstance(key, dict) and key.get("tasks") else None,
                      job.subject_id, job.exam))
        conn.commit()
    finally:
        conn.close()
    _finish(job, "Колоквиумот е подготвен: отвори го во Колоквиум и почни кога си спремен.")


def run_key(job):
    d = job.data
    if d["provider"] == "vezilka" and not vezilka_ready():
        return _finish(job, "", vezilka_chat([], None)[1])
    work = Path(d["work"])
    started = time.time()
    ed = work / "exams" / job.exam
    if d["provider"] == "vezilka" and not d.get("resume"):
        exam = json.loads((ed / "exam.json").read_text(encoding="utf-8"))
        tasks = exam.get("tasks") or []
        if not tasks:
            return _finish(job, "", "За минат испит (PDF) клучот засега го прави Claude.")
        data, err = _vezilka_json(job, SYSTEM_JSON, "Реши ги задачите целосно, чекор по чекор, и напиши бодување. Одговори со "
                                  f"{KEY_SHAPE}\n\nЗАДАЧИ:\n" + json.dumps(tasks, ensure_ascii=False))
        if err:
            return _finish(job, "", err)
        (ed / "key.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    else:
        _, _, err = _claude(job)
        if err:
            return _finish(job, "", err)
    key = _read_json(ed / "key.json", started)
    if not isinstance(key, dict) or not key.get("tasks"):
        return _finish(job, "Не е напишан клуч (key.json).")
    conn = connect()
    try:
        conn.execute("UPDATE tests SET answer_key = ? WHERE subject_id = ? AND ext_id = ?",
                     (study.dumps(key["tasks"]), job.subject_id, job.exam))
        conn.commit()
    finally:
        conn.close()
    _finish(job, "Клучот е готов: Колоквиум → Клуч.")


def run_review(job):
    d = job.data
    if d["provider"] == "vezilka" and not vezilka_ready():
        return _finish(job, "", vezilka_chat([], None)[1])
    work = Path(d["work"])
    started = time.time()
    ed = work / "exams" / job.exam
    if d["provider"] == "vezilka" and not d.get("resume"):
        answers = ed / "answers.json"
        if not answers.exists():
            return _finish(job, "", "Ривју на слики од рачно пишување засега прави Claude (VEZILKA е за усни и текстуални одговори).")
        exam = json.loads((ed / "exam.json").read_text(encoding="utf-8"))
        key = json.loads((ed / "key.json").read_text(encoding="utf-8")) if (ed / "key.json").exists() else None
        data, err = _vezilka_json(job, SYSTEM_JSON,
                                  "Прегледај ги одговорите на ученикот (усни, автоматски препознаен говор — не казнувај грешки во транскрипцијата). "
                                  "Бодувај од 100 според поените на задачите и клучот. Одговори со "
                                  '{"title": "...", "score": 62, "max": 100, "grade": "7", "summary": "Markdown", "strengths": ["..."], '
                                  '"tasks": [{"n": "1", "title": "...", "points": 12, "max": 20, "verdict": "точно|делумно|неточно|не е решено", '
                                  '"your_answer": "...", "mistakes": ["..."], "correct": "Markdown", "advice": "..."}], '
                                  '"weak": [{"title": "...", "kind": "theorem", "note": "...", "explain": "Markdown"}]}\n\n'
                                  f"ТЕСТ: {json.dumps(exam.get('tasks'), ensure_ascii=False)}\n\nКЛУЧ: {json.dumps(key, ensure_ascii=False)}\n\n"
                                  f"ОДГОВОРИ: {answers.read_text(encoding='utf-8')}")
        if err:
            return _finish(job, "", err)
        (ed / "review.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    else:
        _, _, err = _claude(job)
        if err:
            return _finish(job, "", err)
    review = _read_json(ed / "review.json", started)
    if not isinstance(review, dict) or "tasks" not in review:
        return _finish(job, "Не е напишано ривју (review.json).")
    conn = connect()
    try:
        ingest_review(conn, job, review)
        conn.commit()
    finally:
        conn.close()
    _finish(job, f"Ривјуто е готово: {review.get('score', '?')} / {review.get('max', '?')} поени, оценка {review.get('grade', '?')}.")


def ingest_review(conn, job, review):
    """Ривјуто во обидот; грешките во `mistakes`; слабите теми во Повторување (како `add_weak_cards`)."""
    aid = job.data["attempt"]
    conn.execute("UPDATE attempts SET review = ?, score = ?, max_points = ?, grade = ? WHERE id = ?",
                 (study.dumps(review), review.get("score"), review.get("max"), str(review.get("grade") or ""), aid))
    conn.execute("DELETE FROM mistakes WHERE source = 'test' AND source_id = ?", (aid,))
    now = study.now()
    for t in review.get("tasks") or []:
        lost = None
        if isinstance(t.get("max"), (int, float)) and isinstance(t.get("points"), (int, float)):
            lost = t["max"] - t["points"]
        topic = None
        for l in t.get("links") or []:
            if isinstance(l, dict) and l.get("file") and l.get("page"):
                topic = study.topic_for(conn, job.subject_id, l["file"], int(l["page"]))
                if topic:
                    break
        for m in t.get("mistakes") or []:
            if m:
                conn.execute("INSERT INTO mistakes (user_id, subject_id, topic_id, title, description, advice, source, source_id, points_lost, created_at)"
                             " VALUES (?, ?, ?, ?, ?, ?, 'test', ?, ?, ?)",
                             (job.user_id, job.subject_id, topic, t.get("title"), str(m), t.get("advice"), aid, lost, now))
    source = f"Колоквиум: {review.get('title')}" if review.get("title") else "Колоквиум"
    for w in review.get("weak") or []:
        if not isinstance(w, dict) or not w.get("title"):
            continue
        file = w.get("file")
        page = int(w.get("page") or 1) if str(w.get("page") or "1").isdigit() else 1
        key = f"{file or ''}|{page}|{w['title']}"
        conn.execute(
            "INSERT INTO srs_items (user_id, subject_id, key, title, kind, note, explain, file, page, video, box, due, reviews, source, topic_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?, '[]', ?, ?)"
            " ON CONFLICT(user_id, subject_id, key) DO UPDATE SET note = excluded.note, explain = excluded.explain, box = 0,"
            " due = excluded.due, source = excluded.source",
            (job.user_id, job.subject_id, key, w["title"], w.get("kind") or "", w.get("note") or "", w.get("explain") or "",
             file, page, now, source, study.topic_for(conn, job.subject_id, file, page) if file else None))


# ─────────────────────────────────────────────────────────────── разговор

QUICK = {
    "page": ("Направи резиме на страница {page} од „{file}“: главни поими, дефиниции, теореми и што да запомнам. "
             "Прочитај ја страницата од PDF-от.", "Резиме на страница {page}"),
    "sel": ("Објасни ми го ова чекор по чекор, со интуиција и мал пример.", "Објасни ја селекцијата"),
    "quiz": ("Испрашај ме: постави ми 3 прашања (од полесно кон потешко) за тековната лекција, во стилот на минатите "
             "испити. Не ги давај одговорите; ќе ти одговорам и ќе ме поправиш.", "Испрашај ме"),
    "step": ("Објасни го тековниот чекор подетално: интуиција, зошто важи, чест пример од испит, и типична грешка.",
             "Објасни го чекорот подетално"),
}


def start_chat(ctx, cmd):
    st = study.step_at(ctx.script, ctx.cursor()) if ctx.script else None
    if cmd.get("cmd") == "quick":
        kind = cmd.get("kind") if cmd.get("kind") in QUICK else "step"
        page = (st or {}).get("page") or 1
        file = (st or {}).get("file") or ctx.subj.get("main_file") or ""
        q, shown = QUICK[kind]
        question, shown = q.format(page=page, file=file), shown.format(page=page)
    else:
        question = (cmd.get("text") or "").strip()[:4000]
        shown = question
    if not question:
        return False
    ctx.conn.execute("INSERT INTO chats (user_id, subject_id, me, text, ts) VALUES (?, ?, 1, ?, ?)",
                     (ctx.uid, ctx.subj["id"], shown, study.now()))
    session = ctx.conn.execute("SELECT chat_session FROM subject_state WHERE user_id = ? AND subject_id = ?",
                               (ctx.uid, ctx.subj["id"])).fetchone()
    data = {"question": question, "context": study.chat_context(ctx), "step": st, "session": session[0] if session else None,
            "history": [[bool(r[0]), r[1]] for r in ctx.conn.execute(
                "SELECT me, text FROM chats WHERE user_id = ? AND subject_id = ? ORDER BY id DESC LIMIT 12",
                (ctx.uid, ctx.subj["id"]))][::-1]}
    return _launch(ctx, "chat", run_chat, data=data)


def run_chat(job):
    d = job.data
    session = None
    if d["provider"] == "claude":
        prompt = f"{d['context']}\n\nПрашање: {d['question']}\n\n{STYLE} Можеш да ги читаш сите материјали од предметот."
        d2 = dict(d, prompt=prompt, resume=d.get("session"))
        job.data = d2
        reply, session, err = run_claude(job, prompt, cwd=d.get("folder") or None, model=d.get("model"), resume=d.get("session"))
        if err:
            reply = f"⚠ {err}"
    else:
        st = d.get("step") or {}
        material = (st.get("explain") or st.get("note") or "")[:4000]
        msgs = [{"role": "system", "content": "Ти си тутор за студенти и ученици во Македонија. Објаснуваш јасно и точно, чекор по чекор, "
                 "на македонски јазик (кирилица); формули во $…$. Ако не си сигурен, кажи го тоа."},
                {"role": "user", "content": f"{d['context']}\n\nМатеријал од тековниот чекор:\n{material}"},
                {"role": "assistant", "content": "Разбрав. Прашај."}]
        for me, text in d.get("history", [])[:-1]:
            msgs.append({"role": "user" if me else "assistant", "content": text[:4000]})
        msgs.append({"role": "user", "content": f"{d['question']}\n\n{STYLE}"})
        reply, err = vezilka_chat(msgs, job)
        if err:
            reply = f"⚠ {err}"
    if job.stopped:
        reply = "⚠ Запрено."
    conn = connect()
    try:
        conn.execute("INSERT INTO chats (user_id, subject_id, me, text, ts) VALUES (?, ?, 0, ?, ?)",
                     (job.user_id, job.subject_id, reply or "⚠ Нема одговор.", study.now()))
        if session:
            conn.execute("INSERT OR REPLACE INTO subject_state (user_id, subject_id, chat_session) VALUES (?, ?, ?)",
                         (job.user_id, job.subject_id, session))
        conn.commit()
    finally:
        conn.close()
