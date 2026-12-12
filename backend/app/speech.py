"""Говор: читање на прашањата (TTS) и препознавање на одговорите (ASR) за усното испрашување.

Ред на избор:
  ASR — VEZILKA API (ако е поставен VEZILKA_ASR_URL) → локално: VEZILKA Whisper (LoRA) во посебен процес
        → whisper-large-v3-turbo → faster-whisper.
  TTS — само VEZILKA API (VEZILKA_TTS_URL или {VEZILKA_BASE_URL}/audio/speech); ако не одговори, гласот на прелистувачот.

Локалните модели работат во `workers/speech_worker.py`, со python што има torch/transformers
(сам се бара: ASR_PYTHON, python-от на серверот, ~/anaconda3, ~/miniconda3).
"""
import array
import hashlib
import io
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
import wave
from pathlib import Path

from . import config
from .providers import model_lock

WORKER = Path(__file__).resolve().parents[1] / "workers" / "speech_worker.py"
IDLE_SEC = int(os.environ.get("SPEECH_IDLE_MIN", "45")) * 60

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
    """Еден процес со модел за препознавање говор; барањата одат едно по едно."""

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
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        logf = open(config.DATA_DIR / f"speech-{self.role}.log", "ab")
        env = dict(os.environ, KN_ASR_MODEL=config.ASR_MODEL, KN_ASR_DEVICE=config.ASR_DEVICE,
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


def _reaper():
    while True:
        time.sleep(60)
        for w in (ASR,):
            if w.running() and not w.lock.locked() and w.last and time.time() - w.last > IDLE_SEC:
                w.stop()
                w.engine = ""


threading.Thread(target=_reaper, daemon=True).start()


# ─────────────────────────────────────────────────────────── VEZILKA API (OpenAI-компатибилно)

def _auth():
    return {"Authorization": f"Bearer {config.VEZILKA_API_KEY}"} if config.VEZILKA_API_KEY else {}


def vezilka_asr(path, prompt=None, data=None, verbose=False):
    """Снимка → (текст, грешка). data: WAV bytes наместо датотеката; verbose: цел одговор со `segments` (време по реченица)."""
    boundary = uuid.uuid4().hex
    fields = {"model": config.VEZILKA_ASR_MODEL or "whisper", "language": "mk", "response_format": "verbose_json" if verbose else "json"}
    if prompt:
        fields["prompt"] = prompt
    body = b"".join(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode() for k, v in fields.items())
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{'window.wav' if data else Path(path).name}\"\r\n"
             "Content-Type: application/octet-stream\r\n\r\n").encode() + (data or Path(path).read_bytes()) + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(config.VEZILKA_ASR_URL, data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}", **_auth()})
    try:
        with model_lock(fields["model"]), urllib.request.urlopen(req, timeout=180) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        print(f"VEZILKA ASR {e.code}: {e.read().decode('utf-8', 'replace')[:200]}", flush=True)
        return None, f"Препознавањето говор на VEZILKA врати грешка {e.code}."
    except Exception as e:
        print(f"VEZILKA ASR: {e}", flush=True)
        return None, "Препознавањето говор на VEZILKA не е достапно."
    try:
        d = json.loads(raw)
    except ValueError:
        return ({"text": raw.strip()} if verbose else raw.strip()), None
    return (d if verbose else (d.get("text") or "").strip()), None


# ── долги снимки (предавања) преку VEZILKA API: прозорци од ~30 s, како `transcribe_window` во работникот ──

API_LONG = {}      # снимката што се транскрибира: декодирана еднаш, па прозорец по прозорец


def _pcm(path):
    """Снимка → (16-битни примероци, честота, канали, грешка). 16-битен WAV се чита директно, друго преку ffmpeg (16 kHz моно)."""
    try:
        with wave.open(str(path)) as w:
            if w.getsampwidth() == 2:
                return w.readframes(w.getnframes()), w.getframerate(), w.getnchannels(), None
    except (wave.Error, EOFError, OSError):
        pass
    exe = shutil.which("ffmpeg")
    if not exe:
        return None, 0, 0, "Нема ffmpeg за да ја прочитам снимката (sudo apt install ffmpeg)."
    try:
        p = subprocess.run([exe, "-nostdin", "-loglevel", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                           capture_output=True, timeout=1800)
    except (OSError, subprocess.SubprocessError):
        p = None
    if not p or p.returncode or not p.stdout:
        return None, 0, 0, "ffmpeg не ја прочита снимката."
    return p.stdout, 16000, 1, None


def _cuts(s, fs, ch, win=30.0, look=6.0):
    """Каде да се сече: на најтивките 0,1 s во последните `look` секунди од секој прозорец (како `cut_points` во работникот).
    s: примероци (array 'h'), fs: примероци во секунда за сите канали заедно."""
    n, step, frame = len(s), int(win * fs), max(ch, int(0.1 * fs) // ch * ch)
    cuts, start = [0], 0
    while n - start > step:
        lo, hi = start + int((win - look) * fs), start + step
        lo -= lo % ch
        best, cut = None, hi
        for a in range(lo, hi - frame + 1, frame):
            e = sum(x * x for x in s[a:a + frame])
            if best is None or e < best:
                best, cut = e, a
        cuts.append(cut)
        start = cut
    cuts.append(n)
    return cuts


def api_window(path, i, prompt=None):
    """Прозорец i од долга снимка преку VEZILKA → ({segments, i, n, end, total}, грешка), ист облик како „tw“ од работникот."""
    if API_LONG.get("path") != path:
        API_LONG.clear()
        pcm, rate, ch, err = _pcm(path)
        if err:
            return None, err
        s = array.array("h")
        s.frombytes(pcm[:len(pcm) // 2 * 2])
        if sys.byteorder == "big":
            s.byteswap()
        API_LONG.update(path=path, s=s, rate=rate, ch=ch, cuts=_cuts(s, rate * ch, ch))
    L = API_LONG
    fs, cuts = L["rate"] * L["ch"], L["cuts"]
    n, out = len(cuts) - 1, []
    if i < n and cuts[i + 1] - cuts[i] > fs // 2:
        a, b = cuts[i], cuts[i + 1]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(L["ch"])
            w.setsampwidth(2)
            w.setframerate(L["rate"])
            w.writeframes(L["s"][a:b].tobytes())
        for attempt in range(3):              # делен сервер: повремено ја прекинува врската, па повтори
            d, err = vezilka_asr(path, prompt, data=buf.getvalue(), verbose=True)
            if not err:
                break
            time.sleep(10 * (attempt + 1))
        if err:
            return None, err
        segs = d.get("segments") or [{"start": 0, "text": d.get("text") or ""}]
        out = [[round(a / fs + (sg.get("start") or 0), 2), (sg.get("text") or "").strip()]
               for sg in segs if (sg.get("text") or "").strip()]
    return {"segments": out, "i": i, "n": n, "end": round(cuts[min(i + 1, n)] / fs, 1), "total": round(len(L["s"]) / fs, 1)}, None


TTS_MAX_BYTES = 1000      # omnivoice одбива input над 1024 бајти (кирилицата е 2 бајти по буква)


def tts_chunks(text, limit=TTS_MAX_BYTES):
    """Текст → парчиња до limit бајти, по реченици (а предолга реченица по зборови)."""
    out, cur = [], ""
    for sent in re.split(r"(?<=[.!?;:])\s+", text.strip()):
        for w in [sent] if len(sent.encode()) <= limit else sent.split():
            if cur and len((cur + " " + w).encode()) > limit:
                out.append(cur)
                cur = ""
            cur = (cur + " " + w).strip()
    return out + [cur] if cur else out


def join_wavs(parts):
    """Повеќе WAV (ист формат од omnivoice) → еден WAV."""
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        for i, p in enumerate(parts):
            with wave.open(io.BytesIO(p)) as w:
                if i == 0:
                    out.setparams(w.getparams())
                out.writeframes(w.readframes(w.getnframes()))
    return buf.getvalue()


def vezilka_tts(text):
    parts = []
    for chunk in tts_chunks(text):
        audio, ctype = vezilka_tts_one(chunk)
        if not audio:
            return None, None
        parts.append(audio)
    if len(parts) == 1:
        return parts[0], ctype
    return (join_wavs(parts), "audio/wav") if all(p[:4] == b"RIFF" for p in parts) else (b"".join(parts), ctype)


def vezilka_tts_one(text):
    # voice="" е стандардниот глас на omnivoice (како во презентацијата на VEZILKA); „default“/„alloy“ враќаат грешка
    payload = {"model": config.VEZILKA_TTS_MODEL or "omnivoice", "input": text, "voice": config.VEZILKA_TTS_VOICE,
               "response_format": "wav"}
    req = urllib.request.Request(tts_url(), data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **_auth()})
    try:
        with model_lock(payload["model"]), urllib.request.urlopen(req, timeout=60) as r:
            return r.read(), r.headers.get("Content-Type") or "audio/wav"
    except urllib.error.HTTPError as e:
        print(f"VEZILKA TTS: {e.code} {e.read()[:300]!r}", flush=True)
    except Exception as e:
        print(f"VEZILKA TTS: {e}", flush=True)
    return None, None


def tts_url():
    base = config.VEZILKA_BASE_URL.rstrip("/")
    return config.VEZILKA_TTS_URL or (base + "/audio/speech" if base else "")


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


def synth(md, voice="marija", rate=0, lang="mk"):
    """Текст (Markdown) → (аудио bytes, content-type, мотор) или (None, None, текст за прелистувачот).
    Глас има само од VEZILKA; voice и rate засега не се праќаат (гласот е VEZILKA_TTS_VOICE)."""
    text = speech_text(md) if lang == "mk" else plain_text(md)
    if not text:
        return None, None, ""
    cache = config.DATA_DIR / "tts"
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(text.encode("utf-8")).hexdigest()[:20]
    for f in cache.glob(key + ".*"):
        return f.read_bytes(), "audio/mpeg" if f.suffix == ".mp3" else "audio/wav", "кеш"
    if tts_url():
        audio, ctype = vezilka_tts(text)
        if audio:
            (cache / (key + (".mp3" if "mpeg" in (ctype or "") else ".wav"))).write_bytes(audio)
            return audio, ctype, "VEZILKA API"
    return None, None, speech_text(md, latin=False) if lang == "mk" else text

def quote_header(v):
    """HTTP заглавијата се latin-1: кирилицата оди со URL-кодирање."""
    from urllib.parse import quote
    return quote(str(v or ""), safe=" ()·-.,")


def status():
    py, torch_ok = find_python()
    return {"python": py, "torch": torch_ok, "asr": {"vezilka": bool(config.VEZILKA_ASR_URL), **ASR.status()},
            "tts": {"vezilka": bool(tts_url())}}


def warm():
    """Вчитај ги моделите однапред (кога почнува усно испрашување), да не се чека на првото прашање."""
    def go():
        if not find_python()[0]:
            return
        if not config.VEZILKA_ASR_URL:
            ASR.warm()
    threading.Thread(target=go, daemon=True).start()
