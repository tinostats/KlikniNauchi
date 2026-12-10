"""Предавања од YouTube (на пр. плејлистите на Eduino): список, увоз во предмет, звук за транскрипт.

Видеата се гледаат вградени од YouTube (без симнување). Само за транскрипт со VEZILKA Whisper се симнува
звукот (yt-dlp), во data/added/<предмет>/Предавања/.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import config

YT_ID = re.compile(r"(?:v=|youtu\.be/|/embed/|/shorts/|/live/)([A-Za-z0-9_-]{11})")


def ytdlp():
    """Команда за yt-dlp: модулот во овој python (venv) или програмата во PATH."""
    try:
        import yt_dlp  # noqa: F401
        return [sys.executable, "-m", "yt_dlp"]
    except ImportError:
        exe = shutil.which("yt-dlp")
        return [exe] if exe else None


MISSING = ("Нема yt-dlp. Во терминал: ~/.local/share/klikni-nauchi/venv/bin/pip install -U yt-dlp")


def video_id(url):
    m = YT_ID.search(url or "")
    return m.group(1) if m else None


def watch_url(vid):
    return f"https://www.youtube.com/watch?v={vid}"


def listing(url, timeout=120):
    """Плејлиста или видео → ([{id, title, duration}], грешка)."""
    cmd = ytdlp()
    if not cmd:
        return None, MISSING
    url = (url or "").strip()
    if not re.match(r"https?://(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/", url):
        return None, "Ова не е YouTube линк."
    m = re.search(r"[?&]list=([\w-]+)", url)
    if m:                                  # „watch?v=…&list=…“ → цела плејлиста
        url = f"https://www.youtube.com/playlist?list={m.group(1)}"
    try:
        p = subprocess.run(cmd + ["--flat-playlist", "-J", "--no-warnings", url], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "YouTube не одговори навреме."
    if p.returncode != 0:
        return None, (p.stderr.strip().splitlines() or ["yt-dlp не успеа"])[-1][:300]
    try:
        data = json.loads(p.stdout)
    except ValueError:
        return None, "Неразбирлив одговор од yt-dlp."
    entries = data.get("entries") if data.get("_type") == "playlist" else [data]
    out = []
    for e in entries or []:
        vid = (e or {}).get("id") or video_id((e or {}).get("url") or "")
        if not vid or len(vid) != 11:
            continue
        title = (e.get("title") or "").strip()
        if title in ("[Private video]", "[Deleted video]"):
            continue
        out.append({"id": vid, "title": title or vid, "duration": int(e["duration"]) if e.get("duration") else None})
    return {"title": data.get("title") or "", "entries": out}, None


def import_entries(conn, subj, entries):
    """Ги додава како предавања (по редот), без датотека: се гледаат од YouTube. → колку се додадени."""
    have = {r[0] for r in conn.execute("SELECT source_url FROM lectures WHERE subject_id = ?", (subj["id"],)) if r[0]}
    n = conn.execute("SELECT COUNT(*) FROM lectures WHERE subject_id = ?", (subj["id"],)).fetchone()[0]
    added = 0
    for e in entries:
        vid = e.get("id") if isinstance(e, dict) else None
        if not vid or not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) or watch_url(vid) in have:
            continue
        n += 1
        num = f"{n:02d}"
        while conn.execute("SELECT 1 FROM lectures WHERE subject_id = ? AND num = ?", (subj["id"], num)).fetchone():
            n += 1
            num = f"{n:02d}"
        conn.execute("INSERT INTO lectures (subject_id, num, title, file, duration, source_url) VALUES (?, ?, ?, NULL, ?, ?)",
                     (subj["id"], num, str(e.get("title") or vid)[:300], e.get("duration"), watch_url(vid)))
        added += 1
    return added


def download_audio(subj, vid, timeout=1800):
    """Само звукот (за транскрипт) → (апсолутна патека, грешка)."""
    cmd = ytdlp()
    if not cmd:
        return None, MISSING
    from .study import own_dir
    folder = own_dir(subj) / "Предавања"
    folder.mkdir(parents=True, exist_ok=True)
    for f in folder.glob(f"{vid}.*"):
        if f.suffix not in (".part", ".ytdl") and f.stat().st_size > 10000:
            return f, None
    try:
        p = subprocess.run(cmd + ["-f", "bestaudio/best", "--no-playlist", "--no-warnings", "-o", str(folder / f"{vid}.%(ext)s"),
                                  watch_url(vid)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "Симнувањето на звукот трае предолго."
    files = [f for f in folder.glob(f"{vid}.*") if f.suffix not in (".part", ".ytdl")]
    if p.returncode != 0 or not files:
        return None, (p.stderr.strip().splitlines() or ["yt-dlp не успеа"])[-1][:300]
    return files[0], None
