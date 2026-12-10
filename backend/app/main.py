"""Кликни Научи: API сервер.

    cd backend && uvicorn app.main:app --reload --port 8000
    http://localhost:8000/docs   ← автоматска документација на сите патеки

Договорот за фронтендот е во docs/API.md.
"""
from typing import Optional

from fastapi import Body, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from . import config, repo
from .db import connect

app = FastAPI(title="Кликни Научи API", version="0.2")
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
