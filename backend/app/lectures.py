"""Транскрибирање на предавања со VEZILKA Whisper, во позадина, по ред (редица), посебно од задачите на Claude.

Резултатот е ист формат како транскриптите од PdfCraft: `[mm:ss] текст` по ред, во `lectures.transcript`.
Додека трае, транскриптот се пополнува постепено, па може да се чита и да се бара уште пред да заврши.
"""
import threading
import time
from pathlib import Path

from . import config, speech
from .db import connect


class TranscribeQueue:
    def __init__(self):
        self.lock = threading.Lock()
        self.items = []            # [(subject_id, num)]
        self.cur = None            # {subject_id, num, done, total, lines, eta, started}
        self.stop_flag = False
        self.errors = {}           # subject_id → последна грешка
        self.thread = None

    def add(self, subject_id, nums):
        with self.lock:
            for n in nums:
                if (subject_id, n) not in self.items and not (self.cur and (self.cur["subject_id"], self.cur["num"]) == (subject_id, n)):
                    self.items.append((subject_id, n))
            self.errors.pop(subject_id, None)
            if not self.thread or not self.thread.is_alive():
                self.stop_flag = False
                self.thread = threading.Thread(target=self._run, daemon=True, name="transcribe")
                self.thread.start()

    def stop(self, subject_id=None):
        """Ја празни редицата (за предметот или сите) и го прекинува тековното предавање."""
        with self.lock:
            self.items = [x for x in self.items if subject_id is not None and x[0] != subject_id]
            if self.cur and (subject_id is None or self.cur["subject_id"] == subject_id):
                self.stop_flag = True

    def status(self, subject_id):
        with self.lock:
            cur = dict(self.cur) if self.cur and self.cur["subject_id"] == subject_id else None
            queue = [n for sid, n in self.items if sid == subject_id]
            err = self.errors.get(subject_id)
        if not cur and not queue and not err:
            return None
        return {"current": cur and cur["num"], "done": cur and cur["done"], "total": cur and cur["total"],
                "lines": cur and cur["lines"], "eta": cur and cur["eta"], "loading": bool(cur and not cur["total"]),
                "phase": cur and cur.get("phase"),
                "queue": queue, "error": err}

    def _run(self):
        while True:
            with self.lock:
                if not self.items:
                    self.cur = None
                    return
                sid, num = self.items.pop(0)
                self.cur = {"subject_id": sid, "num": num, "done": 0, "total": 0, "lines": 0, "eta": None, "started": time.time()}
                self.stop_flag = False
            try:
                err = self._one(sid, num)
            except Exception as e:                    # noqa: BLE001
                print(f"транскрипт {num}: {type(e).__name__}: {e}", flush=True)
                err = "транскрибирањето не успеа. Деталите се во терминалот на серверот."
            if err and err != "Запрено.":
                with self.lock:
                    self.errors[sid] = f"Предавање {num}: {err}"

    def _one(self, sid, num):
        conn = connect()
        try:
            s = conn.execute("SELECT folder, title, slug FROM subjects WHERE id = ?", (sid,)).fetchone()
            r = conn.execute("SELECT file, title, transcript, source_url FROM lectures WHERE subject_id = ? AND num = ?", (sid, num)).fetchone()
        finally:
            conn.close()
        if not s or not r or not (r[0] or r[3]):
            return "нема снимка"
        from .study import safe_abs
        subj = {"folder": s[0], "slug": s[2], "id": sid}
        if r[0]:
            path = safe_abs(subj, r[0])
            if not path:
                return f"не ја најдов снимката {r[0]}"
        else:                                         # од линк: само звукот, за транскрипт
            from . import youtube
            vid = youtube.video_id(r[3])
            if not vid:
                return "не е линк од YouTube или BigBlueButton"
            with self.lock:
                if self.cur:
                    self.cur["phase"] = "download"
            path, err = youtube.download_audio(subj, vid)
            with self.lock:
                if self.cur:
                    self.cur["phase"] = ""
            if err:
                return err
        out_dir = config.DATA_DIR / "transcripts"
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{sid}-{num}.txt"
        header = f"# Предавање {num}: {r[1]}\n"
        old = r[2] if r[2] and "] " in r[2] else None    # постоечки транскрипт: ако се прекине, се враќа
        last = [0.0]

        def restore():
            if old is None:
                return save()                        # прв пат: делот што е направен останува
            c = connect()
            try:
                c.execute("UPDATE lectures SET transcript = ? WHERE subject_id = ? AND num = ?", (old, sid, num))
                c.commit()
            finally:
                c.close()

        def save(final=False):
            try:
                lines = [ln for ln in out.read_text(encoding="utf-8").splitlines() if ln.strip()]
            except OSError:
                return
            cleaned = []
            for ln in lines:                       # без измислици на тишина/шум
                stamp, _, text = ln.partition("] ")
                text = speech.clean_transcript(text)
                if text:
                    cleaned.append(f"{stamp}] {text}")
            c = connect()
            try:
                c.execute("UPDATE lectures SET transcript = ? WHERE subject_id = ? AND num = ?",
                          (header + "\n".join(cleaned) + ("\n" if cleaned else ""), sid, num))
                if final and self.cur and self.cur.get("total"):
                    c.execute("UPDATE lectures SET duration = COALESCE(duration, ?) WHERE subject_id = ? AND num = ?",
                              (int(self.cur["total"]), sid, num))
                c.commit()
            finally:
                c.close()

        api = bool(config.VEZILKA_ASR_URL)          # VEZILKA Whisper на нивниот сервер; без адреса: локално, во работникот

        def free():
            if api:
                speech.API_LONG.clear()
            else:
                speech.ASR.call("tw_free", timeout=30)

        prompt = f"{s[1]}. {r[1]}."
        t0, i, n, lines = time.time(), 0, 1, 0
        with open(out, "w", encoding="utf-8") as f:
            while i < n:
                with self.lock:
                    stop = self.stop_flag
                if stop:
                    restore()
                    free()
                    return "Запрено."
                msg, err = (speech.api_window(str(path), i, prompt) if api else
                            speech.ASR.call("tw", timeout=900, path=str(path), i=i, prompt=prompt))
                if err:
                    restore()
                    free()
                    return err
                n = msg.get("n") or 1
                for t, text in msg.get("segments") or []:
                    h, rem = divmod(int(t), 3600)
                    stamp = f"{h}:{rem // 60:02d}:{rem % 60:02d}" if h else f"{rem // 60:02d}:{rem % 60:02d}"
                    f.write(f"[{stamp}] {text}\n")
                    lines += 1
                    prompt = text[-200:]             # следниот прозорец продолжува од тука
                f.flush()
                done, total = msg.get("end") or 0, msg.get("total") or 0
                el = time.time() - t0
                with self.lock:
                    if self.cur:
                        self.cur.update(done=done, total=total, lines=lines,
                                        eta=round(el / max(done, 1) * (total - done)) if done else None)
                if old is None and time.time() - last[0] > 20:   # делумниот транскрипт веднаш се гледа во „Предавања“
                    last[0] = time.time()
                    save()
                i += 1
        free()
        save(final=True)
        return None


TQ = TranscribeQueue()
