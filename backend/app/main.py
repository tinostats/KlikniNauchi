"""Кликни Научи: сервер.

    bash backend/run.sh   →   http://localhost:8000      (апликацијата)
                              http://localhost:8000/docs (REST API, docs/API.md)

`/` е придружната апликација од PdfCraft Study (web/companion.html), со истите патеки што ги имаше
`companion.rs`: /api/state, /api/cmd, /api/exam, /api/upload, /m, /v, /t, /x, /p. Логиката е во study.py.
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from . import analysis, config, games, repo, speech, study
from .db import connect, migrate
from .providers import JOBS

WEB = Path(__file__).resolve().parent.parent / "web"



@asynccontextmanager
async def lifespan(_app):
    migrate()                      # нови табели/колони во постоечка база, без бришење
    from .providers import kill_strays
    kill_strays()                  # Claude што останал од претходното пуштање (на пр. --reload среде лекција)
    yield


app = FastAPI(title="Кликни Научи API", version="0.3", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


def get_conn():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


@app.exception_handler(repo.NotFound)
async def _not_found(_, exc):
    return JSONResponse({"detail": f"Не е пронајдено: {exc}"}, status_code=404)


@app.exception_handler(repo.Forbidden)
async def _forbidden(_, exc):
    return JSONResponse({"detail": str(exc), "citation": exc.citation}, status_code=403)


U = config.USER_ID


# ─────────────────────────────────────────────────────────────── општо

@app.get("/api/health")
def health():
    return {"ok": True, "db": str(config.DB_PATH), "provider": config.DEFAULT_PROVIDER,
            "vezilka_configured": bool(config.VEZILKA_BASE_URL and config.VEZILKA_API_KEY)}


@app.get("/api/me")
def me(conn=Depends(get_conn)):
    return repo.get_user(conn, U)


@app.patch("/api/me")
def update_me(fields: dict = Body(...), conn=Depends(get_conn)):
    if "provider" in fields and fields["provider"] not in ("vezilka", "claude"):
        raise HTTPException(400, "provider: vezilka или claude")
    if "level" in fields and fields["level"] not in ("faculty", "high", "primary"):
        raise HTTPException(400, "level: faculty, high или primary")
    return repo.update_user(conn, U, fields)


# ─────────────────────────────────────────────────────────────── предмети

@app.get("/api/subjects")
def subjects(conn=Depends(get_conn)):
    return repo.list_subjects(conn, U)


@app.get("/api/subjects/{slug}")
def subject(slug: str, conn=Depends(get_conn)):
    return repo.get_subject(conn, slug, U)


@app.get("/api/subjects/{slug}/notes")
def subject_notes(slug: str, conn=Depends(get_conn)):
    return repo.get_subject_notes(conn, slug)


@app.get("/api/subjects/{slug}/topics")
def topics(slug: str, conn=Depends(get_conn)):
    return repo.list_topics(conn, slug)


@app.get("/api/subjects/{slug}/lessons")
def lessons(slug: str, conn=Depends(get_conn)):
    return repo.list_lessons(conn, slug, U)


@app.get("/api/subjects/{slug}/modules")
def modules(slug: str, conn=Depends(get_conn)):
    return repo.list_modules(conn, slug)


@app.get("/api/subjects/{slug}/modules/{name}", response_class=HTMLResponse)
def module_html(slug: str, name: str, conn=Depends(get_conn)):
    return HTMLResponse(repo.get_module_html(conn, slug, name))


@app.get("/api/subjects/{slug}/materials")
def materials(slug: str, conn=Depends(get_conn)):
    return repo.list_materials(conn, slug)


@app.get("/api/subjects/{slug}/lectures")
def lectures(slug: str, conn=Depends(get_conn)):
    return repo.list_lectures(conn, slug)


@app.get("/api/subjects/{slug}/lectures/{num}")
def lecture(slug: str, num: str, conn=Depends(get_conn)):
    return repo.get_lecture(conn, slug, num)


@app.get("/api/subjects/{slug}/lectures/{num}/video")
def lecture_video(slug: str, num: str, conn=Depends(get_conn)):
    return FileResponse(repo.lecture_file(conn, slug, num))


@app.get("/api/subjects/{slug}/tests")
def tests(slug: str, conn=Depends(get_conn)):
    return repo.list_tests(conn, slug, U)


@app.get("/api/subjects/{slug}/mistakes")
def mistakes(slug: str, conn=Depends(get_conn)):
    return repo.list_mistakes(conn, slug, U)


@app.get("/api/subjects/{slug}/srs")
def srs(slug: str, due: bool = False, conn=Depends(get_conn)):
    return repo.list_srs(conn, slug, U, due_only=due)


@app.get("/api/subjects/{slug}/stats")
def stats(slug: str, days: int = 60, conn=Depends(get_conn)):
    return repo.study_stats(conn, slug, U, days)


# ─────────────────────────────────────────────────────────────── лекции

@app.get("/api/lessons/{lesson_id}")
def lesson(lesson_id: int, conn=Depends(get_conn)):
    return repo.get_lesson(conn, lesson_id, U)


@app.put("/api/lessons/{lesson_id}/steps/{idx}/done")
def step_done(lesson_id: int, idx: int, conn=Depends(get_conn)):
    return repo.mark_step(conn, lesson_id, idx, U, done=True)


@app.delete("/api/lessons/{lesson_id}/steps/{idx}/done")
def step_undone(lesson_id: int, idx: int, conn=Depends(get_conn)):
    return repo.mark_step(conn, lesson_id, idx, U, done=False)


@app.put("/api/lessons/{lesson_id}/cursor")
def cursor(lesson_id: int, body: dict = Body(...), conn=Depends(get_conn)):
    return repo.set_cursor(conn, lesson_id, int(body.get("part", 0)), int(body.get("step", 0)))


# ─────────────────────────────────────────────────────────────── материјали, тестови

@app.get("/api/materials/{material_id}/file")
def material_file(material_id: int, conn=Depends(get_conn)):
    p = repo.material_file(conn, material_id)
    return FileResponse(p, filename=p.name, content_disposition_type="inline")


@app.get("/api/tests/{test_id}")
def test(test_id: int, key: bool = False, conn=Depends(get_conn)):
    return repo.get_test(conn, test_id, with_key=key)


@app.get("/api/tests/{test_id}/attempts")
def attempts(test_id: int, conn=Depends(get_conn)):
    return repo.list_attempts(conn, test_id, U)


@app.get("/api/attempts/{attempt_id}")
def attempt(attempt_id: int, conn=Depends(get_conn)):
    return repo.get_attempt(conn, attempt_id, U)


# ─────────────────────────────────────────────────────────────── настани

@app.post("/api/events")
def event(ev: dict = Body(...), conn=Depends(get_conn)):
    try:
        return repo.add_event(conn, U, ev)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ─────────────────────────────────────────────────────────────── придружната апликација (Study)

def _page(name):
    return HTMLResponse((WEB / name).read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


@app.get("/", response_class=HTMLResponse)
def companion_page():
    return _page("companion.html")


@app.get("/api/state")
def state(conn=Depends(get_conn)):
    data = study.snapshot(conn, U, JOBS.get(U))
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@app.post("/api/cmd", status_code=204)
def cmd(body: dict = Body(...), conn=Depends(get_conn)):
    study.command(conn, U, body, JOBS)
    return Response(status_code=204)


@app.get("/api/exam/{ext_id}")
def exam(ext_id: str, conn=Depends(get_conn)):
    d = study.exam_detail(conn, U, ext_id)
    if not d:
        raise HTTPException(404, "нема таков колоквиум")
    return d


@app.post("/api/subjects/new")
def subject_new(body: dict = Body(...), conn=Depends(get_conn)):
    slug = study.create_subject(conn, U, body.get("title"), body.get("level"), body.get("grade"))
    if not slug:
        raise HTTPException(400, "внеси име на предметот")
    return {"slug": slug}


@app.post("/api/subjects/{slug}/upload")
async def subject_upload(slug: str, request: Request, name: str = "", kind: str = ""):
    """Материјал за нов предмет: телото е самиот фајл (без multipart), се пишува на диск во делови."""
    import os
    import tempfile
    limit = 2 * 1024 ** 3
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=config.DATA_DIR, prefix=".upload-")
    size = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, "фајлот е преголем (над 2 GB)")
                f.write(chunk)
        conn = connect()
        try:
            got = study.add_material(conn, slug, name, lambda target: os.replace(tmp, target), kind or None)
            conn.commit()
        finally:
            conn.close()
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    if not got:
        raise HTTPException(400, "овој вид фајл не оди тука (програма: PDF/docx, литература: PDF/слики/презентации, тестови: PDF/слики, снимки: видео/аудио)")
    return {"path": got[0], "kind": got[1], "bytes": size}


@app.get("/api/materials")
def materials_page(conn=Depends(get_conn)):
    d = study.materials_list(conn, U)
    if d is None:
        raise HTTPException(404, "нема отворен предмет")
    return JSONResponse(d, headers={"Cache-Control": "no-store"})


@app.post("/api/youtube/list")
async def youtube_list(body: dict = Body(...)):
    from . import youtube
    data, err = await run_in_threadpool(youtube.listing, str(body.get("url") or ""))
    if err:
        raise HTTPException(400, err)
    return data


@app.post("/api/youtube/import")
def youtube_import(body: dict = Body(...), conn=Depends(get_conn)):
    from . import youtube
    subj = study.current_subject(conn, study.user(conn, U))
    if not subj:
        raise HTTPException(404, "нема отворен предмет")
    n = youtube.import_entries(conn, subj, body.get("entries") or [])
    conn.commit()
    return {"added": n}


@app.get("/api/analysis")
def analysis_page(conn=Depends(get_conn)):
    d = analysis.analyze(conn, U)
    if not d:
        raise HTTPException(404, "нема отворен предмет")
    return JSONResponse(d, headers={"Cache-Control": "no-store"})


@app.post("/api/upload")
async def upload(request: Request, exam: str = "", name: str = ""):
    body = await request.body()
    conn = connect()
    try:
        saved = study.save_upload(conn, U, exam, name, body)
    finally:
        conn.close()
    if not saved:
        raise HTTPException(400, "лошо прикачување")
    return {"name": saved}


# ─────────────────────────────────────────────────────────────── усно испрашување (говор)

@app.post("/api/asr")
async def asr(request: Request, exam: str = "", n: str = ""):
    """Снимка од микрофонот (тело на барањето) → текст. Со exam и n снимката се чува кон одговорот."""
    body = await request.body()
    if not body:
        raise HTTPException(400, "празна снимка")
    if len(body) > 60 * 1024 * 1024:
        raise HTTPException(413, "снимката е преголема")
    text, engine, err, name = await run_in_threadpool(study.oral_upload, U, body, request.headers.get("content-type"), exam, n)
    if err:
        raise HTTPException(503, err)
    return {"text": text, "engine": engine, "audio": name}


@app.post("/api/tts")
async def tts(body: dict = Body(...), conn=Depends(get_conn)):
    """Текст (Markdown со формули) → аудио. Ако нема глас на серверот: 404 со текстот за гласот на прелистувачот.
    Гласот и брзината се од Профил → ♿ Пристапност (Марија / Александар); „voice“/„rate“ во барањето се за копчето „Пробај“."""
    a = study.clean_a11y({**(study.user(conn, U)["settings"].get("a11y") or {}),
                          **{k: body[k] for k in ("voice", "rate") if k in body}})
    lang = body.get("lang") if body.get("lang") in study.LANGS else "mk"     # јазикот на лекцијата што се чита
    audio, ctype, info = await run_in_threadpool(speech.synth, str(body.get("text") or "")[:4000], a["voice"], a["rate"], lang)
    if audio is None:
        return JSONResponse({"text": info}, status_code=404)
    return Response(audio, media_type=ctype, headers={"X-Engine": speech.quote_header(info), "Cache-Control": "no-store"})


@app.get("/api/games/words")
def games_words(conn=Depends(get_conn)):
    """🎮 Wordle: поими од курсот (4–7 букви) со навестување од кој чекор се."""
    return games.words(conn, U)


@app.get("/api/games/pointless")
def games_pointless(n: int = 5, conn=Depends(get_conn)):
    """🎮 Без поени: теми и точни одговори со поени по реткост на испитите и во материјалите (првпат го чита текстот на PDF-овите)."""
    return games.pointless(conn, U, max(1, min(10, n)))


@app.get("/api/speech")
def speech_status():
    return speech.status()


@app.post("/api/speech/warm", status_code=204)
def speech_warm():
    speech.warm()
    return Response(status_code=204)


@app.get("/p/{ext_id}", response_class=HTMLResponse)
def print_page(ext_id: str):
    return _page("print.html")


@app.get("/pdf/{ext_id}")
def print_pdf(ext_id: str):
    # Нема headless прелистувач: страницата сама отвора дијалог за печатење (Save as PDF).
    raise HTTPException(404, "no headless browser")


@app.get("/m/{name:path}", response_class=HTMLResponse)
def module_page(name: str, conn=Depends(get_conn)):
    html = study.module_html(conn, U, name)
    if html is None:
        raise HTTPException(404, "нема таков модул")
    return HTMLResponse(html)


@app.get("/v/{num}")
def video(num: str, conn=Depends(get_conn)):
    p = study.lecture_path(conn, U, num)
    if not p:
        raise HTTPException(404, "нема видео")
    return FileResponse(p)


@app.get("/t/{num}")
def transcript(num: str, conn=Depends(get_conn)):
    t = study.transcript(conn, U, num)
    if not t:
        raise HTTPException(404, "нема транскрипт")
    return t


@app.get("/x/{ext_id}/{name}")
def answer(ext_id: str, name: str, conn=Depends(get_conn)):
    subj = study.current_subject(conn, study.user(conn, U))
    p = study.answer_file(subj, ext_id, name) if subj else None
    if not p:
        raise HTTPException(404, "нема")
    return FileResponse(p)


@app.get("/f")
def material_by_path(path: str, conn=Depends(get_conn)):
    """PDF од материјалите (копчињата „📄 … стр. N“): се отвора во нов таб, на страницата од #page=N."""
    p = study.material_path(conn, U, path)
    if not p:
        return HTMLResponse(
            "<meta charset=utf-8><body style='font:15px system-ui;padding:40px;background:#0e1014;color:#e8eaf0'>"
            "Овој извор не е достапен како датотека (не е во материјалите или не е јавен).</body>", status_code=404)
    return FileResponse(p, filename=p.name, content_disposition_type="inline")


@app.get("/pg")
def material_page(path: str, page: int = 1, w: int = 1000, conn=Depends(get_conn)):
    """Страница од PDF како PNG за ▶ Час."""
    png = study.material_page_png(conn, U, path, page, w)
    if not png:
        raise HTTPException(404, "нема страница")
    return Response(png, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.get("/i18n.json")
def i18n():
    """Преводи на натписите (Профил → 🌐 јазик); се вчитува само ако јазикот не е македонски."""
    return FileResponse(WEB / "i18n.json", media_type="application/json", headers={"Cache-Control": "no-cache"})


@app.get("/katex/{rel:path}")
def katex(rel: str):
    """KaTeX без интернет: од папката на PdfCraft (или KATEX_DIR). Ако го нема, страницата сама зема од CDN."""
    base = config.KATEX_DIR.resolve()
    p = (base / rel).resolve()
    if base not in p.parents or not p.is_file():
        raise HTTPException(404, "нема")
    return FileResponse(p)
