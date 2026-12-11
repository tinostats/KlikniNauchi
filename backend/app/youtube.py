"""Предавања од линк — YouTube (на пр. плејлистите на Eduino) или снимки од BigBlueButton (на пр. ФИНКИ):
список, увоз во предмет, звук за транскрипт.

Видеата се гледаат вградени (без симнување). Само за транскрипт со VEZILKA Whisper се симнува
звукот (yt-dlp, а за BigBlueButton директно), во data/added/<предмет>/Предавања/.
"""
import http.client
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

from . import config

YT_ID = re.compile(r"(?:v=|youtu\.be/|/embed/|/shorts/|/live/)([A-Za-z0-9_-]{11})")
BBB = re.compile(r"https?://[\w.:-]+/playback/presentation/[\d.]+/(?:playback\.html\?meetingId=)?([0-9a-f]{40}-\d{13})")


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
    """Ознака на видеото: id од YouTube, а за BigBlueButton самиот линк (без вишокот на крајот)."""
    m = BBB.search(url or "")
    if m:
        return m.group(0)
    m = YT_ID.search(url or "")
    return m.group(1) if m else None


def watch_url(vid):
    return vid if BBB.fullmatch(vid) else f"https://www.youtube.com/watch?v={vid}"


def ytdlp_error(p):
    """Причината од yt-dlp е на англиски: оди во терминалот, а на екранот порака на македонски."""
    print(f"yt-dlp: {p.stderr.strip()[-300:]}", flush=True)
    return "YouTube не го даде видеото: приватно е, избришано или нема интернет."


def bbb_open(link, path, timeout=30):
    return urllib.request.urlopen(urljoin(link, f"/presentation/{BBB.match(link)[1]}/{path}"), timeout=timeout)


def bbb_listing(links):
    """Линкови од снимки → ист формат како `listing`. Насловите често се исти, па се додава датумот."""
    out = []
    for link in links:
        try:
            with bbb_open(link, "metadata.xml") as r:
                rec = ET.fromstring(r.read(1_000_000))
            name = rec.find("meeting").get("name") or "Предавање"
            day = time.strftime("%d.%m.%Y", time.localtime(int(rec.findtext("start_time")) / 1000))
            ms = int(rec.findtext("playback/duration") or 0)
        except (OSError, http.client.HTTPException, ET.ParseError, AttributeError, TypeError, ValueError) as e:
            print(f"BigBlueButton: {e}", flush=True)
            return None, f"Снимката не се отвора: {link}"
        out.append({"id": link, "title": f"{name} · {day}", "duration": ms // 1000 or None})
    return {"title": "BigBlueButton", "entries": out}, None


def listing(url):
    """Линкови, секој во свој ред (YouTube плејлиста/видео или BigBlueButton) → ({title, entries: [{id, title, duration}]}, грешка)."""
    title, out = "", {}
    for link in (url or "").split() or [""]:
        bbb = [m.group(0) for m in BBB.finditer(link)]
        data, err = bbb_listing(bbb) if bbb else yt_listing(link)
        if err:
            return None, err
        title = title or data["title"]
        for e in data["entries"]:
            out.setdefault(e["id"], e)
    return {"title": title, "entries": list(out.values())}, None


def yt_listing(url, timeout=120):
    """Плејлиста или видео од YouTube, ист формат како `listing`."""
    if not re.match(r"https?://(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/", url):
        return None, f"Ова не е линк од YouTube или од снимка на BigBlueButton: {url[:200]}"
    cmd = ytdlp()
    if not cmd:
        return None, MISSING
    m = re.search(r"[?&]list=([\w-]+)", url)
    if m:                                  # „watch?v=…&list=…“ → цела плејлиста
        url = f"https://www.youtube.com/playlist?list={m.group(1)}"
    try:
        p = subprocess.run(cmd + ["--flat-playlist", "-J", "--no-warnings", url], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "YouTube не одговори навреме."
    if p.returncode != 0:
        return None, ytdlp_error(p)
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
    """Ги додава како предавања (по редот), без датотека: се гледаат од линкот. → колку се додадени."""
    have = {r[0] for r in conn.execute("SELECT source_url FROM lectures WHERE subject_id = ?", (subj["id"],)) if r[0]}
    n = conn.execute("SELECT COUNT(*) FROM lectures WHERE subject_id = ?", (subj["id"],)).fetchone()[0]
    added = 0
    for e in entries:
        vid = e.get("id") if isinstance(e, dict) else None
        if not vid or video_id(watch_url(vid)) != vid or watch_url(vid) in have:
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
    from .study import own_dir
    folder = own_dir(subj) / "Предавања"
    folder.mkdir(parents=True, exist_ok=True)
    if BBB.fullmatch(vid):
        return bbb_audio(folder, vid)
    cmd = ytdlp()
    if not cmd:
        return None, MISSING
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
        return None, ytdlp_error(p)
    return files[0], None


def bbb_audio(folder, link):
    """Звукот на снимката е во webcams.webm (и кога нема камера) → (апсолутна патека, грешка)."""
    out = folder / f"{BBB.match(link)[1]}.webm"
    if out.exists():
        return out, None
    part = out.with_suffix(".part")
    try:
        with bbb_open(link, "video/webcams.webm", timeout=60) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f)
            if r.length:                   # врската падна пред крајот, а read() не јавува грешка
                return None, "Симнувањето на звукот прекина. Обиди се пак."
    except (OSError, http.client.HTTPException) as e:
        print(f"BigBlueButton: {e}", flush=True)
        return None, "Звукот не се симна. Провери го интернетот и обиди се пак."
    part.replace(out)
    return out, None
