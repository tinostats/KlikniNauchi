"""Модели и задачи во позадина (како `start_job` во study_ui.rs).

Провајдерот го избира ученикот во Profile:
- `claude`: локален Claude Code (`claude -p`), исто како PdfCraft. Во демото работи само на лаптопот со најавен Claude.
- `vezilka`: VEZILKA API (OpenAI-компатибилен). Без клуч во `.env` враќа објаснување наместо одговор.

Засега: разговор (`ask`, `quick`). Лекции, колоквиуми, ривју и клуч доаѓаат во следниот дел, со истиот механизам.
"""
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import config, study
from .db import connect

STYLE = "(Одговарај на македонски, кирилица; формули во $…$.)"
QUICK = {
    "page": ("Направи резиме на страница {page} од „{file}“: главни поими, дефиниции, теореми и што да запомнам. "
             "Прочитај ја страницата од PDF-от.", "Резиме на страница {page}"),
    "sel": ("Објасни ми го ова чекор по чекор, со интуиција и мал пример.", "Објасни ја селекцијата"),
    "quiz": ("Испрашај ме: постави ми 3 прашања (од полесно кон потешко) за тековната лекција, во стилот на минатите "
             "испити. Не ги давај одговорите; ќе ти одговорам и ќе ме поправиш.", "Испрашај ме"),
    "step": ("Објасни го тековниот чекор подетално: интуиција, зошто важи, чест пример од испит, и типична грешка.",
             "Објасни го чекорот подетално"),
}


def claude_bin():
    found = shutil.which("claude")
    if found:
        return found
    for p in ("~/.local/bin/claude", "~/.claude/local/claude"):
        p = os.path.expanduser(p)
        if os.path.exists(p):
            return p
    return None


def describe_tool(name, inp):
    """Што прави Claude, за лентата горе (како `describe_tool`)."""
    base = lambda p: os.path.basename(str(p or "")) or "датотека"
    if name in ("Read",):
        return f"Читам {base(inp.get('file_path'))}"
    if name in ("Grep",):
        return f"Барам: „{inp.get('pattern', '')}“"
    if name in ("Glob",):
        return "Ги гледам материјалите"
    return f"{name}"


class Job:
    def __init__(self, user_id, subject_id, kind):
        self.user_id = user_id
        self.subject_id = subject_id
        self.kind = kind
        self.started = int(time.time())
        self.progress = []
        self.exam = None
        self.proc = None
        self.stopped = False

    def note(self, text):
        self.progress.append((int(time.time()), text))
        self.progress = self.progress[-40:]

    def public(self):
        return {"kind": self.kind, "secs": int(time.time()) - self.started, "exam": self.exam,
                "progress": [[t, x] for t, x in reversed(self.progress[-14:])]}


class Jobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.running = {}                                  # user_id → Job

    def get(self, user_id):
        with self.lock:
            j = self.running.get(user_id)
            return j.public() if j else None

    def stop(self, user_id):
        with self.lock:
            j = self.running.get(user_id)
        if j:
            j.stopped = True
            if j.proc and j.proc.poll() is None:
                j.proc.terminate()

    # — разговор ——————————————————————————————————————————————

    def ask(self, ctx, cmd):
        with self.lock:
            if ctx.uid in self.running:
                return
        st = study.step_at(ctx.script, ctx.cursor()) if ctx.script else None
        if cmd.get("cmd") == "quick":
            kind = cmd.get("kind") if cmd.get("kind") in QUICK else "step"
            page = (st or {}).get("page") or 1
            file = (st or {}).get("file") or ctx.subj.get("main_file") or ""
            q, shown = QUICK[kind]
            question, shown = q.format(page=page, file=file), shown.format(page=page)
        else:
            question = (cmd.get("text") or "").strip()
            shown = question
        if not question:
            return
        ctx.conn.execute("INSERT INTO chats (user_id, subject_id, me, text, ts) VALUES (?, ?, 1, ?, ?)",
                         (ctx.uid, ctx.subj["id"], shown, int(time.time())))
        job = Job(ctx.uid, ctx.subj["id"], "chat")
        info = {
            "provider": ctx.u.get("provider") or config.DEFAULT_PROVIDER,
            "model": ctx.u["settings"].get("chat_model") or "sonnet",
            "folder": ctx.subj.get("folder"),
            "context": study.chat_context(ctx),
            "step": st,
            "question": question,
            "session": (ctx.conn.execute("SELECT chat_session FROM subject_state WHERE user_id = ? AND subject_id = ?",
                                         (ctx.uid, ctx.subj["id"])).fetchone() or [None])[0],
            "history": [[bool(r[0]), r[1]] for r in ctx.conn.execute(
                "SELECT me, text FROM chats WHERE user_id = ? AND subject_id = ? ORDER BY id DESC LIMIT 12",
                (ctx.uid, ctx.subj["id"]))][::-1],
        }
        with self.lock:
            self.running[ctx.uid] = job
        threading.Thread(target=self._run_chat, args=(job, info), daemon=True, name="chat").start()

    def _run_chat(self, job, info):
        session = None
        try:
            if info["provider"] == "claude":
                reply, session = run_claude(job, info)
            else:
                reply = run_vezilka(job, info)
        except Exception as e:                             # noqa: BLE001 — грешката оди во разговорот
            reply = f"⚠ Грешка: {e}"
        if job.stopped:
            reply = "⚠ Запрено."
        conn = connect()
        try:
            conn.execute("INSERT INTO chats (user_id, subject_id, me, text, ts) VALUES (?, ?, 0, ?, ?)",
                         (job.user_id, job.subject_id, reply or "⚠ Нема одговор.", int(time.time())))
            if session:
                conn.execute("INSERT OR REPLACE INTO subject_state (user_id, subject_id, chat_session) VALUES (?, ?, ?)",
                             (job.user_id, job.subject_id, session))
            conn.commit()
        finally:
            conn.close()
            with self.lock:
                self.running.pop(job.user_id, None)


def run_claude(job, info):
    """`claude -p … --output-format stream-json`, во папката на предметот, како PdfCraft."""
    exe = claude_bin()
    if not exe:
        return "⚠ Claude Code не е инсталиран на овој компјутер. Избери VEZILKA во Profile.", None
    prompt = f"{info['context']}\n\nПрашање: {info['question']}\n\n{STYLE} Можеш да ги читаш сите материјали од предметот."
    args = [exe, "-p", prompt, "--output-format", "stream-json", "--verbose", "--allowedTools", "Read,Glob,Grep"]
    if info.get("model"):
        args += ["--model", info["model"]]
    if info.get("session"):
        args += ["--resume", info["session"]]
    cwd = info["folder"] if info.get("folder") and os.path.isdir(info["folder"]) else None
    job.note("почнувам…")
    job.proc = subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8")
    result, session, texts = None, None, []
    deadline = time.time() + 600
    for line in job.proc.stdout:
        if time.time() > deadline:
            job.proc.terminate()
            break
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        session = ev.get("session_id") or session
        if ev.get("type") == "assistant":
            for item in (ev.get("message") or {}).get("content") or []:
                if item.get("type") == "tool_use":
                    job.note(describe_tool(item.get("name"), item.get("input") or {}))
                elif item.get("type") == "text" and item.get("text", "").strip():
                    texts.append(item["text"])
                    job.note("пишувам…")
        elif ev.get("type") == "result":
            result = ev.get("result")
    job.proc.wait(timeout=30)
    if not result and texts:
        result = texts[-1]
    if not result:
        err = (job.proc.stderr.read() or "").strip().splitlines()[-1:] if job.proc.stderr else []
        result = "⚠ Claude запре." + (f" ({err[0][:200]})" if err else "")
    return result, session


def run_vezilka(job, info):
    """VEZILKA: OpenAI-компатибилен `/chat/completions`. Без клуч: објаснување."""
    if not (config.VEZILKA_BASE_URL and config.VEZILKA_API_KEY):
        return ("⚠ VEZILKA API уште не е поставен. Во `.env` додај `VEZILKA_BASE_URL`, `VEZILKA_API_KEY` и `VEZILKA_MODEL` "
                "(ги добиваме на хакатонот), или во **Profile** избери Claude.")
    job.note("VEZILKA размислува…")
    st = info.get("step") or {}
    material = (st.get("explain") or st.get("note") or "")[:4000]
    messages = [{"role": "system", "content": "Ти си тутор за студенти и ученици во Македонија. "
                 "Објаснуваш јасно и точно, чекор по чекор, на македонски јазик (кирилица); формули во $…$. "
                 "Ако не си сигурен, кажи го тоа."},
                {"role": "user", "content": f"{info['context']}\n\nМатеријал од тековниот чекор:\n{material}"}]
    for me, text in info.get("history", [])[:-1]:
        messages.append({"role": "user" if me else "assistant", "content": text[:4000]})
    messages.append({"role": "user", "content": f"{info['question']}\n\n{STYLE}"})
    body = json.dumps({"model": config.VEZILKA_MODEL or "default", "messages": messages, "temperature": 0.3}).encode()
    req = urllib.request.Request(config.VEZILKA_BASE_URL.rstrip("/") + "/chat/completions", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {config.VEZILKA_API_KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return f"⚠ VEZILKA одговори со грешка {e.code}: {e.read().decode('utf-8', 'ignore')[:300]}"
    except urllib.error.URLError as e:
        return f"⚠ Не можам да стигнам до VEZILKA: {e.reason}"
    return (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip() or "⚠ Празен одговор."


JOBS = Jobs()
