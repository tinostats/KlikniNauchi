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
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.concurrency import run_in_threadpool

from . import analysis, announcements, auth, coding, config, demo, games, repo, speech, store, study
from .db import connect, migrate, session
from .providers import JOBS

WEB = Path(__file__).resolve().parent.parent / "web"



@asynccontextmanager
async def lifespan(_app):
    demo.prepare()                 # празен сервер: seed/app.db; папките @data/… → DATA_DIR
    migrate()                      # нови табели/колони во постоечка база, без бришење
    with session() as conn:
        announcements.seed(conn)   # конкурсите и праксите што ги нема во базата
    from .providers import kill_strays
    kill_strays()                  # Claude што останал од претходното пуштање (на пр. --reload среде лекција)
    yield


PUBLIC = {"/", "/api/health", "/api/state", "/api/store", "/api/announcements", "/api/login", "/api/register", "/api/logout", "/api/guest", "/admin", "/api/admin/upload"}


def user_id(request: Request):
    """Кој е најавен (None само за PUBLIC). Важи за сите патеки на апликацијата: без најава 401, туѓ предмет 404."""
    with session() as conn:
        uid = auth.session_user(conn, request.cookies.get(auth.COOKIE))
        if uid is not None:
            repo.check_owner(conn, uid, request.path_params)
        elif request.url.path not in PUBLIC and not request.url.path.startswith(("/katex/", "/javno")) \
                and not (request.method == "GET" and request.url.path.startswith("/api/store/")):
            raise HTTPException(401, "Најави се за да го користиш ова.")
    return uid


app = FastAPI(title="Кликни Научи API", version="0.3", lifespan=lifespan, dependencies=[Depends(user_id)])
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


# ─────────────────────────────────────────────────────────────── општо

@app.get("/api/health")
def health():
    return {"ok": True, "db": str(config.DB_PATH), "provider": config.DEFAULT_PROVIDER,
            "vezilka_configured": bool(config.VEZILKA_BASE_URL and config.VEZILKA_API_KEY)}


@app.get("/api/me")
def me(conn=Depends(get_conn), U=Depends(user_id)):
    return repo.get_user(conn, U)


@app.patch("/api/me")
def update_me(fields: dict = Body(...), conn=Depends(get_conn), U=Depends(user_id)):
    if "provider" in fields and fields["provider"] not in ("vezilka", "claude"):
        raise HTTPException(400, "provider: vezilka или claude")
    if "level" in fields and fields["level"] not in study.LEVELS:
        raise HTTPException(400, "level: " + ", ".join(study.LEVELS))
    return repo.update_user(conn, U, fields)


# ─────────────────────────────────────────────────────────────── најава

def _enter(conn, uid, request, response):
    token = auth.open_session(conn, uid)
    conn.commit()                  # get_conn запишува дури по одговорот, а прозорецот веднаш бара /api/state
    response.set_cookie(auth.COOKIE, token, max_age=auth.MAX_AGE, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")


@app.post("/api/register", status_code=204)
def register(request: Request, response: Response, body: dict = Body(...), conn=Depends(get_conn), U=Depends(user_id)):
    try:      # од пробна сметка: истата сметка добива име и лозинка, па напредокот останува
        uid = auth.register(conn, body.get("username"), body.get("email"), body.get("password"), into=U if demo.is_guest(conn, U) else None)
    except ValueError as e:
        raise HTTPException(400, str(e))
    _enter(conn, uid, request, response)


@app.post("/api/guest", status_code=204)
def guest(request: Request, response: Response, conn=Depends(get_conn), U=Depends(user_id)):
    """Пробна сметка без регистрација, со демо-курсевите (само на јавното демо, GUEST_DEMO=1)."""
    if U is not None:
        return
    if not demo.enabled(conn):
        raise HTTPException(404, "Нема пробна сметка на овој сервер.")
    ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (request.client.host if request.client else "")
    if not demo.allowed(ip):
        raise HTTPException(429, "Премногу пробни сметки од оваа адреса. Обиди се за еден час или регистрирај се.")
    _enter(conn, demo.new_guest(conn), request, response)


@app.get("/javno", response_class=HTMLResponse)
def javno(conn=Depends(get_conn)):
    """Курсевите како обичен HTML (без JavaScript), за оценувачи и пребарувачи."""
    return HTMLResponse(demo.catalog(conn))


@app.get("/javno/{sid}/{lid}", response_class=HTMLResponse)
def javno_lesson(sid: int, lid: int, conn=Depends(get_conn)):
    page = demo.lesson_page(conn, sid, lid)
    if page is None:
        raise HTTPException(404, "Нема таква јавна лекција.")
    return HTMLResponse(page)


@app.get("/admin", response_class=HTMLResponse)
def admin_page():
    if not config.ADMIN_KEY:
        raise HTTPException(404, "нема")
    return HTMLResponse(demo.ADMIN_PAGE)


@app.put("/api/admin/upload")
async def admin_upload(request: Request, name: str, offset: int = 0, done: int = 0):
    """Tar со материјали (од scripts/make_seed.py) → DATA_DIR, во делови (прокси-серверите ограничуваат големина на барање).
    Секој дел се додава на `.upload-<name>.tar` од `offset`; со done=1 се распакува и брише. Само со X-Admin-Key = ADMIN_KEY."""
    import hmac
    import re
    if not config.ADMIN_KEY:
        raise HTTPException(404, "нема")
    if not hmac.compare_digest(request.headers.get("x-admin-key", ""), config.ADMIN_KEY):
        raise HTTPException(403, "Погрешен клуч.")
    if not re.fullmatch(r"[\w-]{1,40}", name):
        raise HTTPException(400, "name")
    tmp = config.DATA_DIR / f".upload-{name}.tar"
    have = tmp.stat().st_size if tmp.exists() else 0
    if offset == 0:
        have = 0
    elif offset != have:
        raise HTTPException(409, f"очекувам offset={have}")
    with open(tmp, "r+b" if offset else "wb") as f:
        f.seek(offset)
        async for chunk in request.stream():
            f.write(chunk)
        f.truncate()
    if not done:
        return PlainTextResponse(str(tmp.stat().st_size))
    try:
        n = await run_in_threadpool(demo.extract, tmp)
    except Exception as e:
        raise HTTPException(400, f"Не успеа: {e}")
    finally:
        tmp.unlink(missing_ok=True)
    return PlainTextResponse(f"{n} фајлови")


@app.post("/api/login", status_code=204)
def login(request: Request, response: Response, body: dict = Body(...), conn=Depends(get_conn)):
    uid = auth.login(conn, body.get("username"), body.get("password"))
    if uid is None:
        raise HTTPException(401, "Погрешно корисничко име или лозинка.")
    _enter(conn, uid, request, response)


@app.post("/api/logout", status_code=204)
def logout(request: Request, response: Response, conn=Depends(get_conn), U=Depends(user_id)):
    if U is not None:
        ctx = study.Ctx(conn, U)
        if (ctx.u.get("activity") or {}).get("kind") in ("study", "practice"):
            study.set_activity(ctx, None)      # тајмерот да не брои додека никој не е најавен
        auth.close_session(conn, request.cookies.get(auth.COOKIE))
        conn.commit()
    response.delete_cookie(auth.COOKIE)


# ─────────────────────────────────────────────────────────────── предмети

@app.get("/api/subjects")
def subjects(conn=Depends(get_conn), U=Depends(user_id)):
    return repo.list_subjects(conn, U)


@app.get("/api/subjects/{slug}")
def subject(slug: str, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.get_subject(conn, slug, U)


@app.get("/api/subjects/{slug}/notes")
def subject_notes(slug: str, conn=Depends(get_conn)):
    return repo.get_subject_notes(conn, slug)


@app.get("/api/subjects/{slug}/topics")
def topics(slug: str, conn=Depends(get_conn)):
    return repo.list_topics(conn, slug)


@app.get("/api/subjects/{slug}/lessons")
def lessons(slug: str, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.list_lessons(conn, slug, U)


@app.get("/api/subjects/{slug}/modules")
def modules(slug: str, conn=Depends(get_conn)):
    return repo.list_modules(conn, slug)


# Модулот може да е од друг корисник (Store): и отворен на цел екран нема пристап до сметката на најавениот.
MODULE_HEADERS = {"Content-Security-Policy": "sandbox allow-scripts allow-popups"}


@app.get("/api/subjects/{slug}/modules/{name}", response_class=HTMLResponse)
def module_html(slug: str, name: str, conn=Depends(get_conn)):
    return HTMLResponse(repo.get_module_html(conn, slug, name), headers=MODULE_HEADERS)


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
def tests(slug: str, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.list_tests(conn, slug, U)


@app.get("/api/subjects/{slug}/mistakes")
def mistakes(slug: str, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.list_mistakes(conn, slug, U)


@app.get("/api/subjects/{slug}/srs")
def srs(slug: str, due: bool = False, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.list_srs(conn, slug, U, due_only=due)


@app.get("/api/subjects/{slug}/stats")
def stats(slug: str, days: int = 60, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.study_stats(conn, slug, U, days)


# ─────────────────────────────────────────────────────────────── лекции

@app.get("/api/lessons/{lesson_id}")
def lesson(lesson_id: int, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.get_lesson(conn, lesson_id, U)


@app.put("/api/lessons/{lesson_id}/steps/{idx}/done")
def step_done(lesson_id: int, idx: int, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.mark_step(conn, lesson_id, idx, U, done=True)


@app.delete("/api/lessons/{lesson_id}/steps/{idx}/done")
def step_undone(lesson_id: int, idx: int, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.mark_step(conn, lesson_id, idx, U, done=False)


@app.put("/api/lessons/{lesson_id}/cursor")
def cursor(lesson_id: int, body: dict = Body(...), conn=Depends(get_conn)):
    return repo.set_cursor(conn, lesson_id, int(body.get("part", 0)), int(body.get("step", 0)))


# ─────────────────────────────────────────────────────────────── Store

@app.get("/api/announcements")
def announcements_list(conn=Depends(get_conn)):
    """Објави: конкурси за упис и пракси, со статус според роковите (и без најава)."""
    return announcements.listing(conn)


@app.get("/api/store")
def store_list(conn=Depends(get_conn), U=Depends(user_id)):
    return JSONResponse(store.listing(conn, U), headers={"Cache-Control": "no-store"})


@app.get("/api/store/{store_id}")
def store_inside(store_id: str, conn=Depends(get_conn)):
    out = store.inside(conn, store_id)
    if not out:
        raise HTTPException(404, "Ова повеќе го нема во „Библиотека“.")
    return out


@app.get("/api/lessons/{lesson_id}/publish")
def publish_preview(lesson_id: int, conn=Depends(get_conn)):
    return store.preview(conn, lesson_id)


@app.put("/api/lessons/{lesson_id}/publish", status_code=204)
def publish(lesson_id: int, body: dict = Body(...), conn=Depends(get_conn)):
    if not store.publish(conn, lesson_id, body.get("title"), body.get("about")):
        raise HTTPException(400, "Внеси име на лекцијата.")
    conn.commit()                  # прозорецот веднаш бара /api/state


@app.delete("/api/lessons/{lesson_id}/publish", status_code=204)
def unpublish(lesson_id: int, conn=Depends(get_conn)):
    store.withdraw(conn, lesson_id)
    conn.commit()


@app.get("/api/subjects/{slug}/publish")
def publish_subject_preview(slug: str, conn=Depends(get_conn)):
    return store.preview(conn, slug, "subjects")


@app.put("/api/subjects/{slug}/publish", status_code=204)
def publish_subject(slug: str, body: dict = Body(...), conn=Depends(get_conn)):
    if not store.publish(conn, slug, body.get("title"), body.get("about"), "subjects"):
        raise HTTPException(400, "Внеси име на предметот.")
    conn.commit()


@app.delete("/api/subjects/{slug}/publish", status_code=204)
def unpublish_subject(slug: str, conn=Depends(get_conn)):
    store.withdraw(conn, slug, "subjects")
    conn.commit()


@app.post("/api/store/{store_id}/take")
def store_take(store_id: str, conn=Depends(get_conn), U=Depends(user_id)):
    slug = store.take(conn, U, store_id)
    if not slug:
        raise HTTPException(404, "Ова повеќе го нема во „Библиотека“.")
    conn.commit()                  # прозорецот веднаш бара /api/state
    return {"slug": slug}


# ─────────────────────────────────────────────────────────────── материјали, тестови

@app.get("/api/materials/{material_id}/file")
def material_file(material_id: int, conn=Depends(get_conn)):
    p = repo.material_file(conn, material_id)
    return FileResponse(p, filename=p.name, content_disposition_type="inline")


@app.get("/api/tests/{test_id}")
def test(test_id: int, key: bool = False, conn=Depends(get_conn)):
    return repo.get_test(conn, test_id, with_key=key)


@app.get("/api/tests/{test_id}/attempts")
def attempts(test_id: int, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.list_attempts(conn, test_id, U)


@app.get("/api/attempts/{attempt_id}")
def attempt(attempt_id: int, conn=Depends(get_conn), U=Depends(user_id)):
    return repo.get_attempt(conn, attempt_id, U)


# ─────────────────────────────────────────────────────────────── настани

@app.post("/api/events")
def event(ev: dict = Body(...), conn=Depends(get_conn), U=Depends(user_id)):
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
def state(conn=Depends(get_conn), U=Depends(user_id)):
    if U is None:
        data = {"v": 1, "web": True, "guest": True, "login_first": config.LOGIN_FIRST, "now": study.now(), "tz": study.local_tz(),
                "subjects": [], "user": {}, "guest_demo": demo.enabled(conn)}
    else:
        data = study.snapshot(conn, U, JOBS.get(U))
        data["demo_guest"] = demo.is_guest(conn, U)
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@app.post("/api/cmd", status_code=204)
def cmd(body: dict = Body(...), conn=Depends(get_conn), U=Depends(user_id)):
    study.command(conn, U, body, JOBS)
    return Response(status_code=204)


@app.get("/api/exam/{ext_id}")
def exam(ext_id: str, conn=Depends(get_conn), U=Depends(user_id)):
    d = study.exam_detail(conn, U, ext_id)
    if not d:
        raise HTTPException(404, "нема таков колоквиум")
    return d


@app.post("/api/subjects/new")
def subject_new(body: dict = Body(...), conn=Depends(get_conn), U=Depends(user_id)):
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


@app.post("/api/code/run")
def code_run(body: dict = Body(...), conn=Depends(get_conn), U=Depends(user_id)):
    """Кодот за задачата од чекорот `step` на активната лекција: едно компајлирање, 2 видливи + 1 скриен тест."""
    ctx, step, code = study.Ctx(conn, U), body.get("step"), str(body.get("code") or "")
    script = ctx.script
    st = study.step_at(script, step) if script and isinstance(step, int) else None
    if not st or not st["code"]:
        raise HTTPException(404, "овој чекор нема задача со код")
    if not code.strip() or len(code) > coding.MAX_CODE:
        raise HTTPException(400, "Напиши код." if not code.strip() else "Кодот е предолг.")
    try:
        out = coding.check(st["code"], code)
        if "tests" in out:         # грешка при компајлирање не е погрешен одговор
            study.count_answer(conn, ctx.lesson, step, "", all(t["ok"] for t in out["tests"]))
        return out
    except coding.UNAVAILABLE:
        raise HTTPException(502, "Сервисите за компајлирање (godbolt.org и wandbox.org) не одговараат. Провери го интернетот и обиди се пак.")


@app.get("/api/materials")
def materials_page(conn=Depends(get_conn), U=Depends(user_id)):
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
def youtube_import(body: dict = Body(...), conn=Depends(get_conn), U=Depends(user_id)):
    from . import youtube
    subj = study.current_subject(conn, study.user(conn, U))
    if not subj:
        raise HTTPException(404, "нема отворен предмет")
    n = youtube.import_entries(conn, subj, body.get("entries") or [])
    conn.commit()
    return {"added": n}


@app.get("/api/analysis")
def analysis_page(conn=Depends(get_conn), U=Depends(user_id)):
    d = analysis.analyze(conn, U)
    if not d:
        raise HTTPException(404, "нема отворен предмет")
    return JSONResponse(d, headers={"Cache-Control": "no-store"})


@app.post("/api/upload")
async def upload(request: Request, exam: str = "", name: str = "", U=Depends(user_id)):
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
async def asr(request: Request, exam: str = "", n: str = "", U=Depends(user_id)):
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
async def tts(body: dict = Body(...), conn=Depends(get_conn), U=Depends(user_id)):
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
def games_words(conn=Depends(get_conn), U=Depends(user_id)):
    """🎮 Wordle: поими од курсот (4–7 букви) со навестување од кој чекор се."""
    return games.words(conn, U)


@app.get("/api/games/pointless")
def games_pointless(n: int = 5, conn=Depends(get_conn), U=Depends(user_id)):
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
def module_page(name: str, conn=Depends(get_conn), U=Depends(user_id)):
    html = study.module_html(conn, U, name)
    if html is None:
        raise HTTPException(404, "нема таков модул")
    return HTMLResponse(html, headers=MODULE_HEADERS)


@app.get("/v/{num}")
def video(num: str, conn=Depends(get_conn), U=Depends(user_id)):
    p = study.lecture_path(conn, U, num)
    if not p:
        raise HTTPException(404, "нема видео")
    return FileResponse(p)


@app.get("/t/{num}")
def transcript(num: str, conn=Depends(get_conn), U=Depends(user_id)):
    t = study.transcript(conn, U, num)
    if not t:
        raise HTTPException(404, "нема транскрипт")
    return t


@app.get("/x/{ext_id}/{name}")
def answer(ext_id: str, name: str, conn=Depends(get_conn), U=Depends(user_id)):
    subj = study.current_subject(conn, study.user(conn, U))
    p = study.answer_file(subj, ext_id, name) if subj else None
    if not p:
        raise HTTPException(404, "нема")
    return FileResponse(p)


@app.get("/f")
def material_by_path(path: str, conn=Depends(get_conn), U=Depends(user_id)):
    """PDF од материјалите (копчињата „📄 … стр. N“): се отвора во нов таб, на страницата од #page=N."""
    p = study.material_path(conn, U, path)
    if not p:
        return HTMLResponse(
            "<meta charset=utf-8><body style='font:15px system-ui;padding:40px;background:#0e1014;color:#e8eaf0'>"
            "Овој извор не е достапен како датотека (не е во материјалите или не е јавен).</body>", status_code=404)
    return FileResponse(p, filename=p.name, content_disposition_type="inline")


@app.get("/pg")
def material_page(path: str, page: int = 1, w: int = 1000, conn=Depends(get_conn), U=Depends(user_id)):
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
