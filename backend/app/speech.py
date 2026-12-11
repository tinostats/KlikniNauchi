"""Говор: читање на прашањата (TTS) и препознавање на одговорите (ASR) за усното испрашување.

Ред на избор:
  ASR — VEZILKA API (ако е поставен VEZILKA_ASR_URL) → локално: VEZILKA Whisper (LoRA) во посебен процес
        → whisper-large-v3-turbo → faster-whisper.
  TTS — VEZILKA API (VEZILKA_TTS_URL) → локален VITS модел ако е поставен TTS_MODEL → espeak-ng → гласот на прелистувачот.
        (Meta MMS-TTS нема македонски, па локален модел засега нема по дифолт.)

Локалните модели работат во `workers/speech_worker.py`, со python што има torch/transformers
(сам се бара: ASR_PYTHON, python-от на серверот, ~/anaconda3, ~/miniconda3).
"""
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import config

WORKER = Path(__file__).resolve().parents[1] / "workers" / "speech_worker.py"
IDLE_SEC = int(os.environ.get("SPEECH_IDLE_MIN", "45")) * 60
TTS_MODEL = os.environ.get("TTS_MODEL", "").strip()          # HF VITS модел за македонски, ако некогаш се најде

# ─────────────────────────────────────────────────────────── текст што се чита на глас

ONES = ["нула", "еден", "два", "три", "четири", "пет", "шест", "седум", "осум", "девет", "десет", "единаесет", "дванаесет",
        "тринаесет", "четиринаесет", "петнаесет", "шеснаесет", "седумнаесет", "осумнаесет", "деветнаесет"]
TENS = ["", "", "дваесет", "триесет", "четириесет", "педесет", "шеесет", "седумдесет", "осумдесет", "деведесет"]
HUNDREDS = ["", "сто", "двесте", "триста", "четиристотини", "петстотини", "шестотини", "седумстотини", "осумстотини", "деветстотини"]


def _parts(n):
    """Деловите на бројот без „и“ (на пр. 1250 → [илјада, двесте, педесет])."""
    out = []
    if n >= 1_000_000:
        m, n = divmod(n, 1_000_000)
        out += ["милион"] if m == 1 else [say_number(m), "милиони"]
    if n >= 1000:
        t, n = divmod(n, 1000)
        out += ["илјада"] if t == 1 else [("две" if t == 2 else say_number(t)), "илјади"]
    if n >= 100:
        h, n = divmod(n, 100)
        out.append(HUNDREDS[h])
    if n >= 20:
        t, n = divmod(n, 10)
        out.append(TENS[t])
    if n:
        out.append(ONES[n])
    return out


def say_number(n):
    """Цел број со зборови: 21 → „дваесет и еден“, 105 → „сто и пет“, 1250 → „илјада двесте и педесет“."""
    n = int(n)
    if n == 0:
        return "нула"
    if n < 0:
        return "минус " + say_number(-n)
    if n >= 10 ** 9:
        return " ".join(ONES[int(d)] for d in str(n))
    p = _parts(n)
    if len(p) > 1 and p[-1] not in ("илјада", "илјади", "милион", "милиони"):
        p.insert(len(p) - 1, "и")
    return " ".join(p)


def _num(m):
    whole, frac = m.group(1), m.group(2)
    s = say_number(whole) if len(whole) <= 9 else " ".join(ONES[int(d)] for d in whole)
    if frac:
        s += " запирка " + (" ".join(ONES[int(d)] for d in frac) if frac.startswith("0") or len(frac) > 3 else say_number(frac))
    return f" {s} "


GREEK = {"alpha": "алфа", "beta": "бета", "gamma": "гама", "delta": "делта", "epsilon": "епсилон", "varepsilon": "епсилон",
         "zeta": "зета", "eta": "ета", "theta": "тета", "vartheta": "тета", "iota": "јота", "kappa": "капа", "lambda": "ламбда",
         "mu": "ми", "nu": "ни", "xi": "кси", "pi": "пи", "rho": "ро", "sigma": "сигма", "tau": "тау", "upsilon": "ипсилон",
         "phi": "фи", "varphi": "фи", "chi": "хи", "psi": "пси", "omega": "омега"}
WORDS = {"cdot": "по", "times": "по", "div": "поделено со", "pm": "плус минус", "mp": "минус плус", "le": "помало или еднакво на",
         "leq": "помало или еднакво на", "ge": "поголемо или еднакво на", "geq": "поголемо или еднакво на", "neq": "не е еднакво на",
         "ne": "не е еднакво на", "approx": "приближно", "sim": "има распределба", "infty": "бесконечност", "sum": "сума",
         "prod": "производ", "int": "интеграл", "lim": "лимес", "to": "тежи кон", "rightarrow": "следува", "Rightarrow": "следува",
         "iff": "ако и само ако", "in": "припаѓа на", "notin": "не припаѓа на", "cup": "унија", "cap": "пресек",
         "emptyset": "празно множество", "varnothing": "празно множество", "subset": "подмножество од", "subseteq": "подмножество од",
         "setminus": "без", "cdots": "и така натаму", "ldots": "и така натаму", "dots": "и така натаму", "sin": "синус", "cos": "косинус",
         "tan": "тангенс", "tg": "тангенс", "ctg": "котангенс", "log": "логаритам", "ln": "природен логаритам", "exp": "е на",
         "max": "максимум", "min": "минимум", "forall": "за секое", "exists": "постои", "mid": "при услов", "partial": "парцијално",
         "Var": "варијанса", "Cov": "коваријанса", "binom": "", "frac": "", "sqrt": ""}
LETTERS = {"A": "а", "B": "бе", "C": "це", "D": "де", "E": "е", "F": "еф", "G": "ге", "H": "ха", "I": "и", "J": "јот", "K": "ка",
           "L": "ел", "M": "ем", "N": "ен", "O": "о", "P": "пе", "Q": "ку", "R": "ер", "S": "ес", "T": "те", "U": "у", "V": "ве",
           "W": "дупло ве", "X": "икс", "Y": "ипсилон", "Z": "зет"}
LATIN = dict(zip("abcdefghijklmnopqrstuvwxyz", ["а", "б", "ц", "д", "е", "ф", "г", "х", "и", "ј", "к", "л", "м", "н", "о", "п",
                                                 "ку", "р", "с", "т", "у", "в", "в", "кс", "ј", "з"]))
BR = r"\{([^{}]*)\}"


def _math(s):
    """LaTeX формула → како се чита на македонски."""
    s = s.replace("\\left", "").replace("\\right", "").replace("\\,", " ").replace("\\;", " ").replace("\\!", "").replace("\\quad", " ")
    s = re.sub(r"\\(?:text|mathrm|mathbf|mathit|operatorname|mathbb|mathcal|boldsymbol)\s*" + BR, r" \1 ", s)
    for _ in range(6):  # однатре кон надвор
        s = re.sub(r"\\[dt]?frac\s*" + BR + r"\s*" + BR, r" (\1) поделено со (\2) ", s)
        s = re.sub(r"\\binom\s*" + BR + r"\s*" + BR, r" \1 над \2 ", s)
        s = re.sub(r"\\sqrt\s*\[([^\]]*)\]\s*" + BR, r" корен со степен \1 од (\2) ", s)
        s = re.sub(r"\\sqrt\s*" + BR, r" корен од (\1) ", s)
        s = re.sub(r"\\(?:overline|bar)\s*" + BR, r" \1 со црта ", s)
        s = re.sub(r"\\hat\s*" + BR, r" \1 капа ", s)
    s = re.sub(r"\^\s*(?:2|\{\s*2\s*\})(?!\w)", " на квадрат ", s)
    s = re.sub(r"\^\s*(?:3|\{\s*3\s*\})(?!\w)", " на куб ", s)
    s = re.sub(r"\^\s*(?:c|\{\s*c\s*\})(?!\w)", " комплемент ", s)
    s = re.sub(r"\^\s*" + BR, r" на степен \1 ", s)
    s = re.sub(r"\^\s*(\S)", r" на степен \1 ", s)
    s = re.sub(r"_\s*" + BR, r" \1 ", s)
    s = re.sub(r"_\s*(\S)", r" \1 ", s)
    s = re.sub(r"\\([A-Za-z]+)", lambda m: f" {GREEK.get(m.group(1).lower(), WORDS.get(m.group(1), ''))} ", s)
    s = re.sub(r"\b([A-Za-z])\(", r"\1 од (", s)  # P(A) → P од A
    s = re.sub(r"\bVar\s*\(", " варијанса од (", s)
    s = re.sub(r"\bCov\s*\(", " коваријанса од (", s)
    s = s.replace("|", " при услов ").replace("!", " факториел ")
    for a, b in (("<=", " помало или еднакво на "), (">=", " поголемо или еднакво на "), ("=", " е еднакво на "), ("<", " помало од "),
                 (">", " поголемо од "), ("+", " плус "), ("-", " минус "), ("*", " по "), ("/", " поделено со "), ("%", " проценти ")):
        s = s.replace(a, b)
    s = re.sub(r"[{}()\[\]\\^_&]", " ", s)
    s = re.sub(r"\b([A-Z]{1,4})\b", lambda m: " " + " ".join(LETTERS[c] for c in m.group(1)) + " ", s)  # AB → а бе
    s = re.sub(r"\b([a-z])\b", lambda m: f" {LETTERS[m.group(1).upper()]} ", s)
    return s


def speech_text(md, latin=True):
    """Markdown со формули → обичен текст за читање (броеви со зборови, формулите изговорени)."""
    s = str(md or "")
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\$\$(.+?)\$\$", lambda m: f" {_math(m.group(1))}. ", s, flags=re.S)
    s = re.sub(r"\$(.+?)\$", lambda m: f" {_math(m.group(1))} ", s, flags=re.S)
    s = re.sub(r"\\\((.+?)\\\)", lambda m: f" {_math(m.group(1))} ", s, flags=re.S)
    s = re.sub(r"[*_`#>|~]+", " ", s)
    s = re.sub(r"\(\s*|\s*\)", ", ", s)
    s = re.sub(r"^\s*[-•]\s+", "", s, flags=re.M)
    s = s.replace("%", " проценти ")
    s = re.sub(r"(?<![\d])(\d+)(?:[.,](\d+))?(?![\d])", _num, s)
    s = re.sub(r"(\d)", lambda m: f" {ONES[int(m.group(1))]} ", s)
    if latin:  # македонскиот глас не знае латиница: ја пресликуваме
        s = re.sub(r"\b([A-Z])\b", lambda m: LETTERS[m.group(1)], s)
        s = re.sub(r"[A-Za-z]", lambda m: LATIN.get(m.group(0).lower(), ""), s)
    s = re.sub(r"\s+([.,;:?!])", r"\1", s)
    s = re.sub(r"([.,;:?!]),|,([.,;:?!])", r"\1\2", s)
    return re.sub(r"[ \t]+", " ", s).strip()


# ─────────────────────────────────────────────────────────── python за локалните модели

_PY = {}


def find_python():
    """Python што може да ги вклучи моделите: (патека, има_torch). Се памти по првото барање."""
    if "py" in _PY:
        return _PY["py"]
    check = ("import importlib.util as u;"
             "print(int(bool(u.find_spec('torch') and u.find_spec('transformers'))), int(bool(u.find_spec('faster_whisper'))))")
    cands = [config.ASR_PYTHON] if config.ASR_PYTHON else []
    cands += [sys.executable, os.path.expanduser("~/anaconda3/bin/python3"), os.path.expanduser("~/miniconda3/bin/python3"),
              os.path.expanduser("~/miniforge3/bin/python3")]
    found = (None, False)
    for py in dict.fromkeys(c for c in cands if c):
        if not os.path.exists(py):
            continue
        try:
            out = subprocess.run([py, "-I", "-c", check], capture_output=True, text=True, timeout=30).stdout.split()
        except Exception:
            continue
        if out[:1] == ["1"]:
            found = (py, True)
            break
        if out[1:2] == ["1"] and not found[0]:
            found = (py, False)
    _PY["py"] = found
    return found


class Worker:
    """Еден процес со модел (asr или tts); барањата одат едно по едно."""

    def __init__(self, role):
        self.role = role
        self.proc = None
        self.q = None
        self.lock = threading.Lock()
        self.seq = 0
        self.last = 0.0
        self.engine = ""
        self.error = ""
        self.loading = False

    def running(self):
        return bool(self.proc and self.proc.poll() is None)

    def _spawn(self):
        py, torch_ok = find_python()
        if not py:
            self.error = "Нема python со torch/transformers или faster-whisper (постави ASR_PYTHON во .env)."
            return False
        if self.role == "tts" and not torch_ok:
            self.error = "За локален глас треба python со torch и transformers."
            return False
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        logf = open(config.DATA_DIR / f"speech-{self.role}.log", "ab")
        env = dict(os.environ, KN_ASR_MODEL=config.ASR_MODEL, KN_ASR_DEVICE=config.ASR_DEVICE, KN_TTS_MODEL=TTS_MODEL,
                   PYTHONUNBUFFERED="1", TOKENIZERS_PARALLELISM="false", TRANSFORMERS_VERBOSITY="error")
        self.proc = subprocess.Popen([py, "-I", "-u", str(WORKER), self.role], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=logf, text=True, encoding="utf-8", cwd=str(config.DATA_DIR), env=env)
        logf.close()
        self.q = queue.Queue()
        threading.Thread(target=self._read, args=(self.proc, self.q), daemon=True).start()
        return True

    @staticmethod
    def _read(proc, q):
        for line in proc.stdout:
            if line.startswith("@@KN "):
                try:
                    q.put(json.loads(line[5:]))
                except ValueError:
                    pass
        q.put(None)

    def stop(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.terminate()
                p.wait(5)
            except Exception:
                p.kill()

    def call(self, op, timeout=300, on_progress=None, **kw):
        """→ (одговор, грешка). on_progress(msg) за долги задачи; ако врати False, задачата се прекинува
        (процесот со моделот се гаси — следниот пат се пали одново)."""
        with self.lock:
            if not self.running() and not self._spawn():
                return None, self.error
            self.seq += 1
            rid = self.seq
            self.loading = not self.engine
            try:
                self.proc.stdin.write(json.dumps({"id": rid, "op": op, **kw}, ensure_ascii=False) + "\n")
                self.proc.stdin.flush()
                deadline = time.time() + timeout
                while True:
                    try:
                        msg = self.q.get(timeout=max(0.1, deadline - time.time()))
                    except queue.Empty:
                        self.stop()
                        return None, "Моделот за говор не одговори навреме."
                    if msg is None:
                        self.proc = None
                        self.engine = ""
                        return None, f"Процесот за говор падна (види data/speech-{self.role}.log)."
                    if msg.get("id") == rid and msg.get("progress"):
                        if on_progress and on_progress(msg) is False:
                            self.stop()
                            self.engine = ""
                            return None, "Запрено."
                        deadline = max(deadline, time.time() + 600)    # додека има напредок, не е заглавено
                        continue
                    if msg.get("id") == rid:
                        break
            except OSError:
                self.stop()
                return None, "Процесот за говор не одговара."
            finally:
                self.loading = False
            self.last = time.time()
            if msg.get("engine"):
                self.engine = msg["engine"]
            self.error = ""
            if msg.get("error"):
                print(f"speech-{self.role}: {msg['error']}", flush=True)
                self.error = "Моделот за говор не успеа. Деталите се во терминалот на серверот."
            return msg, self.error or None

    def warm(self):
        if self.running() and self.engine or self.lock.locked():
            return
        threading.Thread(target=self.call, args=("warm", 900), daemon=True).start()

    def status(self):
        return {"running": self.running(), "engine": self.engine, "loading": self.loading, "error": self.error}


ASR = Worker("asr")
TTS = Worker("tts")


def _reaper():
    while True:
        time.sleep(60)
        for w in (ASR, TTS):
            if w.running() and not w.lock.locked() and w.last and time.time() - w.last > IDLE_SEC:
                w.stop()
                w.engine = ""


threading.Thread(target=_reaper, daemon=True).start()


# ─────────────────────────────────────────────────────────── VEZILKA API (OpenAI-компатибилно)

def _auth():
    return {"Authorization": f"Bearer {config.VEZILKA_API_KEY}"} if config.VEZILKA_API_KEY else {}


def vezilka_asr(path, prompt=None):
    boundary = uuid.uuid4().hex
    fields = {"model": config.VEZILKA_ASR_MODEL or "whisper-1", "language": "mk", "response_format": "json"}
    if prompt:
        fields["prompt"] = prompt
    body = b"".join(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode() for k, v in fields.items())
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{Path(path).name}\"\r\n"
             "Content-Type: application/octet-stream\r\n\r\n").encode() + Path(path).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(config.VEZILKA_ASR_URL, data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}", **_auth()})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        print(f"VEZILKA ASR {e.code}: {e.read().decode('utf-8', 'replace')[:200]}", flush=True)
        return None, f"Препознавањето говор на VEZILKA врати грешка {e.code}."
    except Exception as e:
        print(f"VEZILKA ASR: {e}", flush=True)
        return None, "Препознавањето говор на VEZILKA не е достапно."
    try:
        return (json.loads(raw).get("text") or "").strip(), None
    except ValueError:
        return raw.strip(), None


def vezilka_tts(text):
    payload = {"model": config.VEZILKA_TTS_MODEL or "tts-1", "input": text, "voice": config.VEZILKA_TTS_VOICE or "default",
               "response_format": "wav"}
    req = urllib.request.Request(config.VEZILKA_TTS_URL, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **_auth()})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read(), r.headers.get("Content-Type") or "audio/wav"
    except Exception:
        return None, None


# ─────────────────────────────────────────────────────────── јавни функции

MK_LETTERS = set("абвгдѓежзѕијклљмнњопрстќуфхцчџш")
HALLUCINATION = re.compile(r"субтит|subtit|продолжение следует|редактор субтитров|amara\.org|dimatorzok|thank you for watching|"
                           r"благодарам што глед|ве молиме претплатете", re.I)


def clean_transcript(text):
    """Whisper измислува текст на шум/тишина („Субтитрувальниця…“, тајландски знаци). Таков текст → празно."""
    t = re.sub(r"(\w)\1{4,}", r"\1", (text or "").strip())     # „ааааааа…“ кога моделот ќе заглави
    letters = [c for c in t.lower() if c.isalpha()]
    if HALLUCINATION.search(t) or not any(c.isalnum() for c in t):
        return ""
    if len(letters) >= 3 and sum(c in MK_LETTERS for c in letters) / len(letters) < 0.5:
        return ""                     # пр. „เฮ“ или украински/англиски измислици; броеви („0,25“) остануваат
    if letters and len(letters) < 3 and not any(c.isdigit() for c in t) and not all(c in MK_LETTERS for c in letters):
        return ""
    return t


def transcribe(path, prompt=None):
    """Снимка → (текст, мотор, грешка). Празен текст = не се слушна јасен говор.
    prompt: текст со термините што се очекуваат (прашањето) — Whisper подобро ги погодува."""
    text, engine, err = _transcribe(path, prompt)
    return (clean_transcript(text) if not err else text), engine, err


def asr_prompt(question, subject=""):
    """Прашањето како „подсетник“ за Whisper: со зборови наместо формули, до ~200 знаци."""
    t = speech_text(question, latin=False)
    return ((subject + ". ") if subject else "") + t[:200]


def _transcribe(path, prompt=None):
    if config.VEZILKA_ASR_URL:
        text, err = vezilka_asr(path, prompt)
        if not err:
            return text, "VEZILKA API", None
        if not find_python()[0]:
            return None, None, err
    msg, err = ASR.call("asr", timeout=600, path=str(path), prompt=prompt or "")
    if err:
        return None, None, err
    return msg.get("text") or "", msg.get("engine") or ASR.engine, None


_ESPEAK = shutil.which("espeak-ng") or shutil.which("espeak")
_MMS_FAIL = [0.0]


_EDGE_FAIL = [0.0]


def edge_ok():
    import importlib.util
    return config.EDGE_TTS_VOICE.lower() != "off" and importlib.util.find_spec("edge_tts") is not None


EDGE_VOICES = {"marija": "mk-MK-MarijaNeural", "aleksandar": "mk-MK-AleksandarNeural"}
# Лекции на другите јазици (Профил → 🌐): женски / машки глас. Влашки → романски, ромски → босански (латиница) — нацрт.
EDGE_LANG = {"en": ("en-US-JennyNeural", "en-US-GuyNeural"), "sq": ("sq-AL-AnilaNeural", "sq-AL-IlirNeural"),
             "sr": ("sr-RS-SophieNeural", "sr-RS-NicholasNeural"), "bs": ("bs-BA-VesnaNeural", "bs-BA-GoranNeural"),
             "tr": ("tr-TR-EmelNeural", "tr-TR-AhmetNeural"), "rup": ("ro-RO-AlinaNeural", "ro-RO-EmilNeural"),
             "rom": ("bs-BA-VesnaNeural", "bs-BA-GoranNeural")}
ESPEAK_LANG = {"en": "en", "sq": "sq", "sr": "sr", "bs": "bs", "tr": "tr", "rup": "ro", "rom": "bs"}


def plain_text(md):
    """За лекциите на другите јазици: само без Markdown (македонското читање на формули и броеви не важи)."""
    s = str(md or "")
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\$+([^$]+)\$+", r" \1 ", s)
    s = re.sub(r"\\[a-zA-Z]+", " ", s)
    s = re.sub(r"[*_`#>|~{}\\^]+", " ", s)
    s = re.sub(r"^\s*[-•]\s+", "", s, flags=re.M)
    return re.sub(r"\s+", " ", s).strip()


def edge_tts(text, out, voice="marija", rate=0, name=None):
    """Природен македонски глас (Марија или Александар) преку edge-tts. Без интернет паѓа, па 10 минути не се обидува.
    EDGE_TTS_VOICE во .env е стандардниот глас кога профилот не избрал („off“ го исклучува)."""
    if not edge_ok() or time.time() - _EDGE_FAIL[0] < 600:
        return False
    name = name or EDGE_VOICES.get(voice) or config.EDGE_TTS_VOICE
    try:
        subprocess.run([sys.executable, "-m", "edge_tts", "--voice", name, f"--rate={int(rate) - 5:+d}%",
                        "--text", text, "--write-media", str(out)], capture_output=True, timeout=90)
    except Exception:
        pass
    if out.exists() and out.stat().st_size > 1000:
        return True
    out.unlink(missing_ok=True)
    _EDGE_FAIL[0] = time.time()
    return False


def synth_other(md, voice, rate, lang):
    """Лекција на друг јазик: глас за тој јазик (edge-tts), па espeak-ng, па прелистувачот."""
    text = plain_text(md)
    if not text:
        return None, None, ""
    edge = config.DATA_DIR / "tts" / "edge"
    edge.mkdir(parents=True, exist_ok=True)
    name = EDGE_LANG[lang][1 if voice == "aleksandar" else 0]
    f = edge / f"{lang}-{voice}{int(rate):+d}-{hashlib.sha1(text.encode('utf-8')).hexdigest()[:20]}.mp3"
    if f.exists() or edge_tts(text, f, voice, rate, name=name):
        return f.read_bytes(), "audio/mpeg", f"{name} (edge-tts)"
    if _ESPEAK:
        try:
            wav = subprocess.run([_ESPEAK, "-v", ESPEAK_LANG.get(lang, "en"), "-s", str(int(155 * (1 + int(rate) / 100))), "--stdout", text],
                                 capture_output=True, timeout=60).stdout
            if wav[:4] == b"RIFF":
                return wav, "audio/wav", "espeak-ng"
        except Exception:
            pass
    return None, None, text


def synth(md, voice="marija", rate=0, lang="mk"):
    """Прашање (Markdown) → (аудио bytes, content-type, мотор) или (None, None, текст за прелистувачот)."""
    if lang in EDGE_LANG:
        return synth_other(md, voice, rate, lang)
    text = speech_text(md)
    if not text:
        return None, None, ""
    cache = config.DATA_DIR / "tts"
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(text.encode("utf-8")).hexdigest()[:20]
    for f in cache.glob(key + ".*"):
        return f.read_bytes(), "audio/mpeg" if f.suffix == ".mp3" else "audio/wav", "кеш"
    if config.VEZILKA_TTS_URL:
        audio, ctype = vezilka_tts(text)
        if audio:
            (cache / (key + (".mp3" if "mpeg" in (ctype or "") else ".wav"))).write_bytes(audio)
            return audio, ctype, "VEZILKA API"
    edge = cache / "edge"                    # посебно, за да не го засени гласот на VEZILKA кога ќе се приклучи
    edge.mkdir(exist_ok=True)
    f = edge / f"{voice}{int(rate):+d}-{key}.mp3"
    if f.exists() or edge_tts(text, f, voice, rate):
        return f.read_bytes(), "audio/mpeg", ("Александар" if voice == "aleksandar" else "Марија") + " (edge-tts)"
    if TTS_MODEL and TTS_MODEL.lower() != "off" and time.time() - _MMS_FAIL[0] > 600:
        out = cache / (key + ".wav")
        msg, err = TTS.call("tts", timeout=300, text=text, out=str(out))
        if not err and out.exists():
            return out.read_bytes(), "audio/wav", msg.get("engine") or TTS_MODEL
        _MMS_FAIL[0] = time.time()
    if _ESPEAK:
        try:
            wav = subprocess.run([_ESPEAK, "-v", "mk", "-s", str(int(155 * (1 + int(rate) / 100))), "--stdout", speech_text(md, latin=False)],
                                 capture_output=True, timeout=60).stdout
            if wav[:4] == b"RIFF":
                return wav, "audio/wav", "espeak-ng"
        except Exception:
            pass
    return None, None, speech_text(md, latin=False)


def quote_header(v):
    """HTTP заглавијата се latin-1: кирилицата оди со URL-кодирање."""
    from urllib.parse import quote
    return quote(str(v or ""), safe=" ()·-.,")


def status():
    py, torch_ok = find_python()
    return {"python": py, "torch": torch_ok, "asr": {"vezilka": bool(config.VEZILKA_ASR_URL), **ASR.status()},
            "tts": {"vezilka": bool(config.VEZILKA_TTS_URL), "espeak": bool(_ESPEAK), "edge": edge_ok(), **TTS.status()}}


def warm():
    """Вчитај ги моделите однапред (кога почнува усно испрашување), да не се чека на првото прашање."""
    def go():
        py, torch_ok = find_python()
        if not py:
            return
        if torch_ok and not config.VEZILKA_TTS_URL and TTS_MODEL and TTS_MODEL.lower() != "off":
            TTS.warm()
        if not config.VEZILKA_ASR_URL:
            ASR.warm()
    threading.Thread(target=go, daemon=True).start()
