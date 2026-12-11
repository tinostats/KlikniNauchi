"""🎮 Игри за повторување на наученото (без сервер за повеќе играчи, без модел — само од материјалите на предметот).

- Wordle: зборот е поим од курсот (задебелени поими во објаснувањата, наслови на дефинициите, поими од програмата и содржината).
- Без поени (Pointless): „кажи поим поврзан со темата“. Најмалку поени носи точниот одговор што НАЈРЕТКО паѓал на
  испитите/тестовите и најретко се спомнува во литературата. 0 = „без поени“, најдобро. Погрешен одговор = 100.
  Броењето е низ текстот на тестовите и литературата (pdftotext, се кешира на диск), без Claude и без токени.
"""
import hashlib
import json
import random
import re
import subprocess
from collections import Counter
from pathlib import Path

from . import config, study

MK = "абвгдѓежзѕијклљмнњопрстќуфхцчџш"
WORD = re.compile(f"[{MK}]+")
STOP = set("""и или но па да не ни се си ќе би бил била било биле е сум си сме сте се има нема на во од за со по до кон при низ
ако кога каде што кој која кое кои чиј тоа тие таа тој ова овие оваа овој она оние ги го ја ги ли му ѝ им нè вè ме те
бидејќи значи туку само уште веќе така како може мора треба нека еден една едно едни два две три прв прва прво второ секој
секоја секое сите сè меѓу помеѓу според преку пред после над под без околу ние вие нив неговиот нејзиниот нивниот исто
дека затоа овде таму тука сега потоа пример примери дефиниција теорема доказ задача вежба забелешка лекција чекор дел
страница глава случај начин однос дадено дадена нека бидат имаме добиваме важи следува затоа значи ист иста исти
барем тогаш точно неточно секогаш никогаш двата двете еднаш двапати следи важно внимавај ниту иако повеќе помалку најмалку
најмногу многу малку некој никој ништо нешто прво второ трето напиши пресметај најди докажи покажи провери даден можен можна
можно мериме бараме вистина друг друга друго други многу целиот целата целото обично често ретко точката горе долу лево десно
бројот бројот секогаш оној оваа сите своите свој своја свое негов нејзин нивни нешто
колоквиум колоквиуми испит испити испитот тест тестот тестови сесија рок јануари февруари јуни јули август септември
октомври ноември декември решение решенија одговор одговори прашање прашања
нула два три четири пет шест седум осум девет десет трите четирите петте
погрешно точно грешка грешки внимание важно забелешка помалиот поголемиот помал поголем често ретко
пробај пробајте учиме учи вежби вежба внимавај запомни повтори прочитај напиши внатре одеднаш испитна""".split())
NUMBERING = re.compile(r"^\s*((пр|зад|задача|пример|чекор|дел|глава)\.?\s*)?[\d.,]+[.)]?\s*(и\s+(пр|зад)\.?\s*[\d.,]+\s*)?[:.)—–-]?\s*", re.I)
PREFIX = re.compile(r"^\s*(дефиниција|теорема|лема|последица|доказ|пример|задача|вежба|забелешка|правило|поим|формула)"
                    r"(\s*[\d.,]+)?\s*[:—–-]\s*", re.I)
BOLD = re.compile(r"\*\*([^*\n]{3,48})\*\*")
TEXT_EXT = (".pdf",)


def _words(s):
    return [w for w in WORD.findall(str(s or "").lower()) if len(w) >= 4 and w not in STOP]


def _clean_title(t):
    return PREFIX.sub("", str(t or "")).strip().strip("„“\".:")


def stem(w):
    """Груб македонски корен: доволно за „веројатноста“ = „веројатност“ = „веројатности“."""
    w = w.lower()
    return w if len(w) <= 4 else w[:max(4, len(w) - 2)]


def _pattern(phrase):
    parts = [re.escape(stem(w)) for w in WORD.findall(phrase.lower())]
    if not parts:
        return None
    return re.compile(r"(?<![" + MK + r"])" + (r"[" + MK + r"]*[^" + MK + r"]{1,3}").join(parts) + r"[" + MK + r"]*")


# ─────────────────────────────────────────────────────────── текстот на материјалите (кеш)

def _pdf_text(path):
    """Целиот текст на PDF-от, мали букви; се чува во data/cache/text (по патека + mtime)."""
    try:
        st = path.stat()
    except OSError:
        return ""
    key = hashlib.sha1(f"{path}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:24]
    cache = config.DATA_DIR / "cache" / "text"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / (key + ".txt")
    if f.exists():
        return f.read_text(encoding="utf-8", errors="ignore")
    try:
        out = subprocess.run(["pdftotext", "-q", "-enc", "UTF-8", str(path), "-"], capture_output=True, timeout=180).stdout
        text = out.decode("utf-8", "ignore").lower()
    except Exception:
        text = ""
    f.write_text(text, encoding="utf-8")
    return text


def corpora(conn, subj):
    """{'exams': текст од тестовите/испитите, 'mat': литература + транскрипти} за броење."""
    exams, mat = [], []
    for m in study.rows(conn.execute("SELECT kind, path FROM materials WHERE subject_id = ? AND kind IN ('test', 'literature', 'slides')",
                                     (subj["id"],))):
        if not m["path"].lower().endswith(TEXT_EXT):
            continue
        p = study.safe_abs(subj, m["path"])
        if p:
            (exams if m["kind"] == "test" else mat).append(_pdf_text(p))
    for (t,) in conn.execute("SELECT transcript FROM lectures WHERE subject_id = ? AND transcript IS NOT NULL", (subj["id"],)):
        mat.append(str(t).lower())
    return {"exams": "\n".join(exams), "mat": "\n".join(mat)}


# ─────────────────────────────────────────────────────────── поими од курсот

def _steps(conn, subj):
    """Сите чекори од сите лекции на предметот, со насловот на под-лекцијата (тема)."""
    out = []
    active = study.active_lesson(conn, subj["id"])
    for les in study.rows(conn.execute("SELECT id, title, parts FROM lessons WHERE subject_id = ? ORDER BY id", (subj["id"],))):
        parts = les["parts"] if isinstance(les["parts"], list) else json.loads(les["parts"] or "[]")
        for st in study.rows(conn.execute("SELECT idx, part, title, kind, note, explain, standard, exam FROM steps WHERE lesson_id = ? ORDER BY idx",
                                          (les["id"],))):
            st["topic"] = (parts[st["part"]].get("title") if st["part"] < len(parts) else "") or les["title"]
            st["lesson"] = les["title"]
            st["goto"] = st["idx"] if active and les["id"] == active["id"] else None
            out.append(st)
    return out


CLITIC = {"ги", "го", "ја", "му", "ѝ", "им", "ме", "те", "ни", "ви"}
QWORDS = {"кога", "кој", "која", "кое", "кои", "што", "како", "каде", "зошто", "колку", "каков", "каква", "какво", "какви", "дали"}


def _term_ok(t, most=5):
    """Поим, а не формула, реченица или нагласен збор: до 5 зборови, барем еден подолг што не е општ збор, без формули."""
    allowed = "\\sA-Za-zα-ωΑ-Ω" + MK + MK.upper() + ",.;:\\-–—„“\"'!?"
    if not t or len(t) > 42 or re.search("[^" + allowed + "]", t) or re.search(r"[A-Za-z]{2,}", t):
        return False
    ws = WORD.findall(t.lower())
    if len(ws) > 1 and (t.rstrip().endswith(("!", "?")) or CLITIC & set(ws) or ws[0] in QWORDS):   # „Внимавај на замките!“, „Најди ги…“ се наслови, не поими
        return False
    return 1 <= len(ws) <= most and len(" ".join(ws)) >= 4 and any(len(w) >= 5 and w not in STOP for w in ws)


def _step_terms(st):
    """Поими од еден чекор: [(поим, дали е главниот поим на чекорот)]. Задебелените во објаснувањето + насловот."""
    out = []
    t = NUMBERING.sub("", _clean_title(st.get("title")))
    if ":" in t:                                             # „Прашална реченица: прашувам нешто“ → „Прашална реченица“
        left, right = (x.strip() for x in t.split(":", 1))
        t = left if _term_ok(left, 4) else right
    if _term_ok(t, 4):
        out.append((t, True))
    for b in BOLD.findall(st.get("explain") or ""):
        b = NUMBERING.sub("", b.strip(" .,:;"))
        if _term_ok(b, 3):
            out.append((b, False))
    return out


def words(conn, user_id):
    """Wordle: поими од курсот со 4–8 букви, со навестување од каде се."""
    subj = study.current_subject(conn, study.user(conn, user_id))
    if not subj:
        return {"words": []}
    found = {}
    def add(w, hint, ref=None, weight=1):
        if not (4 <= len(w) <= 8) or w in STOP or not all(c in MK for c in w):
            return
        x = found.setdefault(w, {"word": w, "hint": hint, "goto": ref, "weight": 0})
        x["weight"] += weight
        if x["goto"] is None and ref is not None:
            x.update(goto=ref, hint=hint)
    for st in _steps(conn, subj):
        for t, main in _step_terms(st):
            for w in _words(t):
                add(w, st["title"], st["goto"], 3 if main else 2)
    prog = subj.get("program") or {}
    for a in prog.get("areas") or []:
        for c in a.get("contents") or []:
            for w in _words(c.get("title")) + [x for k in c.get("concepts") or [] for x in _words(k)]:
                add(w, f"Програма: {c.get('title')}", None, 2)
    for (t,) in conn.execute("SELECT title FROM topics WHERE subject_id = ?", (subj["id"],)):
        for w in _words(t):
            add(w, f"Содржина: {t}", None, 1)
    text = corpora(conn, subj)                 # само зборови што навистина ги има во материјалите (ако ги има)
    alltext = text["exams"] + "\n" + text["mat"]
    out = sorted((x for x in found.values() if x["weight"] >= 2 and (not alltext.strip() or x["word"] in alltext)), key=lambda x: -x["weight"])
    return {"words": out[:400]}


def pointless(conn, user_id, n=5):
    """Без поени: n теми, за секоја листа точни одговори од лекциите со поени по реткост (испити ×2 + материјали)."""
    subj = study.current_subject(conn, study.user(conn, user_id))
    if not subj:
        return {"rounds": []}
    topics = {}
    for st in _steps(conn, subj):
        t = topics.setdefault(st["topic"], {"topic": st["topic"], "lesson": st["lesson"], "terms": {}})
        for term, main in _step_terms(st):
            key = " ".join(WORD.findall(term.lower()))
            hint = (st.get("exam") or {}).get("count") if main and isinstance(st.get("exam"), dict) else 0
            t["terms"].setdefault(key, {"answer": term, "goto": st["goto"], "title": st["title"], "exam_hint": hint or 0, "main": main})
    topics = [t for t in topics.values() if len(t["terms"]) >= 4]
    if not topics:
        return {"rounds": [], "why": "Треба барем една лекција со неколку поими — направи лекција па пробај пак."}
    text = corpora(conn, subj)
    rounds = []
    for t in random.sample(topics, len(topics)):
        if len(rounds) >= n:
            break
        answers = []
        for key, a in t["terms"].items():
            pat = _pattern(key)
            ex = len(pat.findall(text["exams"])) if pat and text["exams"] else 0
            ex = max(ex, int(a.get("exam_hint") or 0))
            mt = len(pat.findall(text["mat"])) if pat and text["mat"] else 0
            if ex == 0 and mt == 0 and not a["main"] and (text["exams"] or text["mat"]):
                continue                       # задебелен збор што го нема никаде во материјалите: не е поим од курсот
            answers.append({"answer": a["answer"], "key": key, "exam": ex, "mat": mt, "goto": a["goto"], "title": a["title"]})
        if len(answers) < 3 or not any(2 * x["exam"] + x["mat"] for x in answers):
            continue                           # нема ништо за броење за оваа тема — не е фер рунда
        top = max((2 * x["exam"] + x["mat"]) for x in answers) or 1
        for x in answers:
            x["score"] = round(100 * (2 * x["exam"] + x["mat"]) / top)
        answers.sort(key=lambda x: -x["score"])
        rounds.append({"topic": t["topic"], "lesson": t["lesson"], "answers": answers[:40]})
    return {"rounds": rounds, "exams": bool(text["exams"]), "mat": bool(text["mat"])}
