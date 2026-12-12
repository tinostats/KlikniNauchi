"""Модели и задачи во позадина (како `start_job` / `run_claude` во study_ui.rs).

Провајдерот го избира ученикот во Profile:
- `claude`: локален Claude Code (`claude -p`), исто како PdfCraft. Во демото работи на лаптопот со најавен Claude.
- `vezilka`: VEZILKA API (OpenAI-компатибилен). Без клуч во `.env` враќа објаснување наместо одговор.

Тука е само механиката (процес, напредок, стоп). Упатствата и внесот во базата се во generate.py.
"""
import json
import os
import shutil
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config


def claude_bin():
    if os.environ.get("CLAUDE_BIN"):
        return os.environ["CLAUDE_BIN"]
    found = shutil.which("claude")
    if found:
        return found
    for p in ("~/.local/bin/claude", "~/.claude/local/claude", "/usr/local/bin/claude", "/usr/bin/claude"):
        p = os.path.expanduser(p)
        if os.path.exists(p):
            return p
    return None


def pdfcraft_cli():
    """`pdfcraft-cli` за PdfCraft MCP (читање PDF, `text_find`), ако е инсталиран."""
    for p in (os.environ.get("PDFCRAFT_CLI"), "~/Applications/pdfcraft-study/pdfcraft-cli", shutil.which("pdfcraft-cli")):
        if p and os.path.isfile(os.path.expanduser(p)):
            return os.path.expanduser(p)
    return None


def describe_tool(name, inp):
    """Што прави Claude, во неколку зборови (како `describe_tool`)."""
    inp = inp or {}
    arg = lambda k: str(inp.get(k) or "")
    base = lambda p: os.path.basename(p) or p
    if name == "Read":
        return f"Читам {base(arg('file_path'))}"
    if name == "Glob":
        return f"Барам фајлови: {arg('pattern')}"
    if name == "Grep":
        return f"Барам „{arg('pattern')}“"
    if name in ("Write", "Edit", "MultiEdit"):
        return f"Пишувам {base(arg('file_path'))}"
    if name == "TodoWrite":
        return "Планирам"
    if name.startswith("mcp__pdfcraft__"):
        sub = name[len("mcp__pdfcraft__"):]
        return {"doc_open": f"Отворам {base(arg('path'))}", "text_extract": "Читам текст од PDF",
                "text_find": f"Барам во PDF: „{arg('query')}“", "page_render": "Гледам страница",
                "render_preview": "Гледам страница"}.get(sub, "Работам со PDF")
    return "Работам"


class Job:
    def __init__(self, user_id, subject_id, kind, exam=None):
        self.user_id = user_id
        self.subject_id = subject_id
        self.kind = kind                    # chat | lesson | toc | exam | review | key | advice
        self.exam = exam
        self.started = int(time.time())
        self.progress = []
        self.proc = None
        self.stopped = False
        self.session = None
        self.data = {}

    def note(self, text):
        text = str(text).strip()
        if text:
            self.progress.append((int(time.time()), text[:140]))
            self.progress = self.progress[-40:]

    def kill(self):
        """Го гаси `claude` заедно со сè што пуштил (MCP, алатки): цела група процеси, прво TERM па KILL."""
        p = self.proc
        if not p or p.poll() is not None:
            return

        def group(sig):
            try:
                os.killpg(os.getpgid(p.pid), sig)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    p.send_signal(sig)
                except OSError:
                    pass
        group(signal.SIGTERM)
        threading.Timer(3, lambda: p.poll() is None and group(signal.SIGKILL)).start()

    def public(self):
        return {"kind": self.kind, "secs": int(time.time()) - self.started, "exam": self.exam,
                "progress": [[t, x] for t, x in reversed(self.progress[-14:])]}


def kill_strays():
    """Го гаси секој процес што го пуштила апликацијата за модел (`claude` и неговите деца, означени со
    KLIKNI_NAUCHI_JOB=1 во околината), вклучително и „сираците“ по рестарт на серверот. Исто што и
    `pkill -f -- "--output-format stream-json"`, но само за Кликни Научи. → колку процеси се згаснати."""
    killed = []
    for pid in os.listdir("/proc") if os.path.isdir("/proc") else []:
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            env = Path(f"/proc/{pid}/environ").read_bytes()
        except OSError:
            continue
        if b"\0KLIKNI_NAUCHI_JOB=1\0" in b"\0" + env:
            killed.append(int(pid))
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in killed:
            try:
                os.killpg(os.getpgid(pid), sig)
            except OSError:
                try:
                    os.kill(pid, sig)
                except OSError:
                    pass
        if sig == signal.SIGTERM and killed:
            time.sleep(1.5)
    if killed:
        print(f"■ згаснати процеси на моделот: {killed}", flush=True)
    return len(killed)


class Jobs:
    """Една задача во позадина по корисник, како во PdfCraft. Запрена задача може да продолжи (`paused`)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.running = {}                   # user_id → Job
        self.paused = {}                    # user_id → {kind, session, exam, subject_id, data}

    def get(self, user_id):
        with self.lock:
            j = self.running.get(user_id)
            return j.public() if j else None

    def busy(self, user_id):
        with self.lock:
            return user_id in self.running

    def paused_kind(self, user_id, subject_id):
        p = self.paused.get(user_id)
        return p["kind"] if p and p["subject_id"] == subject_id else None

    def start(self, job, target):
        """Ја пушта `target(job)` во нишка. False ако корисникот веќе има задача."""
        with self.lock:
            if job.user_id in self.running:
                return False
            self.running[job.user_id] = job
            self.paused.pop(job.user_id, None)

        def run():
            try:
                target(job)
            finally:
                with self.lock:
                    if self.running.get(job.user_id) is job:
                        self.running.pop(job.user_id, None)
        threading.Thread(target=run, daemon=True, name=f"job-{job.kind}").start()
        return True

    def stop(self, user_id):
        """Стоп веднаш: задачата се откачува (прозорецот е слободен), процесот се гаси во позадина.
        Ако задачата е среде барање кон VEZILKA, нејзиниот одговор се фрла (`stopped`)."""
        with self.lock:
            j = self.running.pop(user_id, None)
            others = bool(self.running)
        if j:
            j.stopped = True
            j.kill()
            self.pause(j)
        if not others:             # kill_strays ги гаси сите процеси, па и задачите на другите корисници
            threading.Thread(target=kill_strays, daemon=True).start()   # и сè што останало од претходно
        return j

    def pause(self, job):
        """Запрена задача со Claude сесија: „▶ Продолжи“ продолжува од каде што застана."""
        if job.session and job.kind != "chat":
            self.paused[job.user_id] = {"kind": job.kind, "session": job.session, "exam": job.exam,
                                        "subject_id": job.subject_id, "data": job.data}


def run_claude(job, prompt, cwd, model=None, resume=None, write=False, add_dirs=(), deny_write=(), mcp_root=None,
               work=None, timeout=3600):
    """`claude -p … --output-format stream-json` (како `run_claude` во study_ui.rs).

    Враќа (одговор, сесија, грешка). `deny_write`: папки во кои не смее да пишува (оригиналните материјали).
    """
    exe = claude_bin()
    if not exe:
        return None, None, "Claude Code не е инсталиран на овој компјутер (claude). Избери VEZILKA во Профил."
    args = [exe, "-p", prompt, "--output-format", "stream-json", "--verbose"]
    if model:
        args += ["--model", model]
    tools = ["Read", "Glob", "Grep", "TodoWrite"] + (["Write", "Edit"] if write else [])
    cli = pdfcraft_cli()
    if cli and mcp_root and work:
        cfg = Path(work) / "mcp.json"
        cfg.write_text(json.dumps({"mcpServers": {"pdfcraft": {"command": cli, "args": ["mcp", "--compact", "--root", str(mcp_root)]}}}),
                       encoding="utf-8")
        args += ["--mcp-config", str(cfg)]
        tools.append("mcp__pdfcraft")
    args += ["--allowedTools", ",".join(tools)]
    for d in add_dirs:
        args += ["--add-dir", str(d)]
    deny = []
    for d in deny_write:
        rule = "//" + str(d).lstrip("/") + "/**"
        deny += [f"Write({rule})", f"Edit({rule})"]
    if deny:
        args += ["--disallowedTools", *deny]
    if resume:
        args += ["--resume", resume]
    job.note("почнувам…")
    try:
        job.proc = subprocess.Popen(args, cwd=cwd if cwd and os.path.isdir(cwd) else None, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                    errors="replace", start_new_session=True,   # своја група: Стоп ги гаси и децата
                                    env=dict(os.environ, KLIKNI_NAUCHI_JOB="1"))  # знак за kill_strays
    except OSError as e:
        return None, None, f"Не можам да го пуштам `claude` ({e})."
    err_lines = []
    threading.Thread(target=lambda: err_lines.extend(job.proc.stderr.read().splitlines()), daemon=True).start()
    if job.stopped:            # Стоп стигнал додека се палеше
        job.kill()
    timer = threading.Timer(timeout, job.kill)
    timer.start()
    result, session, texts, is_error = None, None, [], False
    try:
        for line in job.proc.stdout:
            if job.stopped:
                break
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            session = ev.get("session_id") or session
            job.session = session or job.session
            if ev.get("type") == "assistant":
                for item in (ev.get("message") or {}).get("content") or []:
                    if item.get("type") == "tool_use":
                        job.note(describe_tool(item.get("name") or "", item.get("input")))
                    elif item.get("type") == "text" and (item.get("text") or "").strip():
                        texts.append(item["text"])
                        job.note(next((l.strip() for l in item["text"].splitlines() if l.strip()), ""))
            elif ev.get("type") == "result":
                result = ev.get("result")
                is_error = bool(ev.get("is_error"))
        try:
            job.proc.wait(timeout=10 if job.stopped else 60)
        except subprocess.TimeoutExpired:
            job.kill()
    finally:
        timer.cancel()
    if job.stopped:
        return None, session, "Запрено."
    if result and not is_error:
        return result, session, None
    if not result and texts and job.proc.returncode == 0:
        return texts[-1], session, None
    err = next((l for l in reversed(err_lines) if l.strip()), "") or (result or "")
    if "auth" in err.lower() or "login" in err.lower() or "sign-in" in err.lower():
        return None, session, "Claude не е најавен. Во терминал: claude auth login"
    print(f"claude: {err.strip()[:300]}", flush=True)          # англиски; на екранот оди само македонски
    if "limit" in err.lower():
        return None, session, "Лимитот на Claude е потрошен. Обиди се подоцна."
    return None, session, "Claude запре. Деталите се во терминалот на серверот."


def vezilka_ready():
    return bool(config.VEZILKA_BASE_URL and config.VEZILKA_API_KEY)


_LOCKS = {}


def model_lock(model):
    """VEZILKA: моделите се делат меѓу сите тимови, па најмногу едно барање истовремено по модел."""
    return _LOCKS.setdefault(model, threading.Lock())


def vezilka_chat(messages, job=None, temperature=0.3, max_tokens=None, timeout=300, model=None):
    """VEZILKA `/chat/completions` (OpenAI формат). Враќа (текст, грешка). model: празно = четот (VEZILKA_MODEL)."""
    if not vezilka_ready():
        return None, ("VEZILKA API уште не е поставен. Во `.env` додај `VEZILKA_BASE_URL`, `VEZILKA_API_KEY` и "
                      "`VEZILKA_MODEL` (ги добиваме на хакатонот), или во Профил избери Claude.")
    if job and not model:
        job.note("VEZILKA размислува…")
    payload = {"model": model or config.VEZILKA_MODEL or "default", "messages": messages, "temperature": temperature}
    if max_tokens:
        payload["max_tokens"] = max_tokens
    req = urllib.request.Request(config.VEZILKA_BASE_URL.rstrip("/") + "/chat/completions",
                                 data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {config.VEZILKA_API_KEY}"})
    try:
        with model_lock(payload["model"]), urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"VEZILKA {e.code}: {e.read().decode('utf-8', 'ignore')[:300]}", flush=True)
        return None, f"VEZILKA одговори со грешка {e.code}."
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"VEZILKA: {getattr(e, 'reason', e)}", flush=True)
        return None, "Не можам да стигнам до VEZILKA. Провери го интернетот."
    if job and job.stopped:
        return None, "Запрено."
    text = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    return (text, None) if text else (None, "VEZILKA врати празен одговор.")


def extract_json(text):
    """JSON од одговор на модел: цел текст, ```json блок, или првиот { … } / [ … ]."""
    if not text:
        return None
    t = text.strip()
    if "```" in t:
        parts = t.split("```")
        for p in parts[1::2]:
            p = p[4:] if p.lower().startswith("json") else p
            try:
                return json.loads(p.strip())
            except ValueError:
                pass
    try:
        return json.loads(t)
    except ValueError:
        pass
    for open_, close in (("{", "}"), ("[", "]")):
        a, b = t.find(open_), t.rfind(close)
        if a != -1 and b > a:
            try:
                return json.loads(t[a:b + 1])
            except ValueError:
                continue
    return None


JOBS = Jobs()
