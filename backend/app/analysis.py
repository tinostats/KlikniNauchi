"""Анализа на слабостите за отворениот предмет: што да се повтори прво, каде се губи време, какви се резултатите.

Сè се пресметува од базата (без модел): грешки од ривјуата, слаби картички, колку паѓа на испит,
колку е совладано и кога последно е учено. Времето по чекор се мери само со согласност (Profile).
"""
import json
import math
import time

from .db import row, rows
from .study import current_subject, local_tz, now, user

DAY = 86400


def _topic_stats(conn, user_id, sid, t):
    stats = {}
    for r in conn.execute("SELECT id, title, file, page, page_end, level, ord, exam_count FROM topics WHERE subject_id = ? ORDER BY ord",
                          (sid,)):
        stats[r["id"]] = {"id": r["id"], "title": r["title"], "file": r["file"], "page": r["page"], "page_end": r["page_end"],
                          "level": r["level"], "exam": r["exam_count"] or 0, "steps": 0, "done": 0, "last": 0,
                          "mistakes": 0, "lost": 0.0, "weak": 0, "cards": 0, "secs": 0}
    if not stats:
        return stats
    for tid, n, done, last in conn.execute(
            "SELECT s.topic_id, COUNT(*), COUNT(p.step_idx), MAX(p.done_at) FROM steps s JOIN lessons l ON l.id = s.lesson_id"
            " LEFT JOIN progress p ON p.lesson_id = s.lesson_id AND p.step_idx = s.idx AND p.user_id = ?"
            " WHERE l.subject_id = ? AND s.topic_id IS NOT NULL GROUP BY s.topic_id", (user_id, sid)):
        if tid in stats:
            stats[tid].update(steps=n, done=done, last=last or 0)
    for tid, n, lost in conn.execute("SELECT topic_id, COUNT(*), COALESCE(SUM(points_lost), 0) FROM mistakes"
                                     " WHERE user_id = ? AND subject_id = ? AND topic_id IS NOT NULL GROUP BY topic_id", (user_id, sid)):
        if tid in stats:
            stats[tid].update(mistakes=n, lost=float(lost or 0))
    for tid, n, weak, last in conn.execute(
            "SELECT topic_id, COUNT(*), SUM(CASE WHEN box <= 1 THEN 1 ELSE 0 END), MAX(due) FROM srs_items"
            " WHERE user_id = ? AND subject_id = ? AND topic_id IS NOT NULL GROUP BY topic_id", (user_id, sid)):
        if tid in stats:
            stats[tid].update(cards=n, weak=weak or 0)
    for tid, secs, last in conn.execute(
            "SELECT s.topic_id, SUM(e.end_at - e.start_at), MAX(e.end_at) FROM events e"
            " JOIN steps s ON s.lesson_id = e.lesson_id AND s.idx = e.step_idx"
            " WHERE e.user_id = ? AND e.subject_id = ? AND e.kind = 'step' AND s.topic_id IS NOT NULL GROUP BY s.topic_id",
            (user_id, sid)):
        if tid in stats:
            stats[tid]["secs"] = secs or 0
            stats[tid]["last"] = max(stats[tid]["last"], last or 0)
    return stats


def _priority(s, t, faculty=True):
    """Колку е итно да се повтори темата. Повеќе: паѓа на испит, грешки, слаби картички, одамна, малку совладано."""
    if not (s["steps"] or s["mistakes"] or s["exam"] or s["cards"]):
        return 0.0, []
    mastery = s["done"] / s["steps"] if s["steps"] else 0.0
    days = (t - s["last"]) / DAY if s["last"] else None
    stale = 2.0 if days is None else min(3.0, 1 + days / 14)
    score = (1 + math.log2(1 + s["exam"])) * (1 + 1.5 * s["mistakes"] + 0.5 * s["weak"]) * stale * (1.25 - 0.75 * mastery)
    why = []
    if s["mistakes"]:
        why.append(f"{s['mistakes']} {'грешка' if s['mistakes'] == 1 else 'грешки'} на {'колоквиум' if faculty else 'тест'}")
    if s["exam"]:
        why.append(f"паѓа ×{s['exam']}")
    if s["weak"]:
        why.append(f"{s['weak']} {'слаба картичка' if s['weak'] == 1 else 'слаби картички'}")
    if s["steps"]:
        why.append(f"{round(100 * mastery)}% совладано")
    if days is None:
        why.append("уште не е учено")
    elif days >= 7:
        why.append(f"учено пред {int(days)} дена")
    return round(score, 2), why


def _days(conn, user_id, sid, t, tz, n=14):
    """Минути по ден (учење / задачи) за последните n дена, по локално време."""
    today = (t + tz) // DAY
    out = {today - i: {"study": 0, "practice": 0} for i in range(n)}
    for kind, a, b in conn.execute("SELECT kind, start_at, end_at FROM events WHERE user_id = ? AND subject_id = ?"
                                   " AND kind IN ('study', 'practice', 'exam') AND end_at >= ?", (user_id, sid, t - (n + 1) * DAY)):
        d = (a + tz) // DAY
        if d in out:
            out[d]["study" if kind == "study" else "practice"] += max(0, (b - a)) // 60
    return [{"day": time.strftime("%d.%m", time.gmtime(d * DAY)), "wd": time.gmtime(d * DAY).tm_wday, **out[d]}
            for d in sorted(out)]


def _slow_steps(conn, user_id, sid):
    out = []
    for r in conn.execute(
            "SELECT e.lesson_id, e.step_idx, SUM(e.end_at - e.start_at) AS secs, COUNT(*) AS visits, s.title, s.kind, s.file, s.page,"
            " l.title AS lesson FROM events e JOIN steps s ON s.lesson_id = e.lesson_id AND s.idx = e.step_idx"
            " JOIN lessons l ON l.id = e.lesson_id WHERE e.user_id = ? AND e.subject_id = ? AND e.kind = 'step'"
            " GROUP BY e.lesson_id, e.step_idx ORDER BY secs DESC LIMIT 6", (user_id, sid)):
        out.append({"title": r["title"], "kind": r["kind"], "lesson": r["lesson"], "file": r["file"], "page": r["page"],
                    "min": round((r["secs"] or 0) / 60, 1), "visits": r["visits"]})
    return out


def _exams(conn, user_id, sid):
    out = []
    for r in rows(conn.execute(
            "SELECT t.ext_id, t.title, t.mode, a.finished_at, a.review FROM attempts a JOIN tests t ON t.id = a.test_id"
            " WHERE t.subject_id = ? AND a.user_id = ? AND a.review IS NOT NULL ORDER BY a.finished_at", (sid, user_id))):
        rv = r["review"] if isinstance(r["review"], dict) else {}
        if rv.get("max"):
            out.append({"id": r["ext_id"], "title": r["title"], "oral": r["mode"] == "oral", "at": r["finished_at"],
                        "score": rv.get("score"), "max": rv.get("max"), "grade": rv.get("grade"),
                        "pct": round(100 * float(rv.get("score") or 0) / float(rv["max"]))})
    return out[-12:]


def _plan(top, goal_min, due_cards, t, tz):
    """Едноставен план до недела: денови до крајот на неделата, теми по приоритет, повторување секој ден."""
    lt = time.gmtime(t + tz)
    left = 7 - lt.tm_wday                                  # вклучувајќи денес
    goal = goal_min or 300
    per_day = max(20, round(goal / 7 / 5) * 5)
    names = ["Понеделник", "Вторник", "Среда", "Четврток", "Петок", "Сабота", "Недела"]
    days, k = [], 0
    for i in range(left):
        items = []
        if due_cards:
            items.append({"kind": "srs", "text": f"Повторување: {min(due_cards, 20)} картички", "min": 10})
        rest = per_day - (10 if due_cards else 0)
        if top:
            tp = top[k % len(top)]
            k += 1
            items.append({"kind": "topic", "text": tp["title"], "min": max(15, rest), "topic": tp["id"]})
        days.append({"day": "Денес" if i == 0 else names[(lt.tm_wday + i) % 7], "items": items})
    return {"goal": goal, "per_day": per_day, "days": days}


def analyze(conn, user_id):
    u = user(conn, user_id)
    subj = current_subject(conn, u)
    if not subj:
        return None
    sid, t, tz = subj["id"], now(), local_tz()
    stats = _topic_stats(conn, user_id, sid, t)
    ranked = []
    for s in stats.values():
        score, why = _priority(s, t, (subj.get("level") or "faculty") == "faculty")
        if score > 0:
            ranked.append(dict(s, score=score, why=why, mastery=round(100 * s["done"] / s["steps"]) if s["steps"] else 0,
                               scope={"title": s["title"], "from": s["page"], "to": s["page_end"]}
                               if s["page"] and s["file"] and s["file"] == subj.get("main_file") else None))
    ranked.sort(key=lambda x: -x["score"])
    mistakes = rows(conn.execute(
        "SELECT m.title, m.description, m.advice, m.points_lost, m.created_at, tp.title AS topic FROM mistakes m"
        " LEFT JOIN topics tp ON tp.id = m.topic_id WHERE m.user_id = ? AND m.subject_id = ? ORDER BY m.created_at DESC, m.id DESC LIMIT 8",
        (user_id, sid)))
    srs = row(conn.execute("SELECT COUNT(*) AS n, SUM(CASE WHEN box <= 1 THEN 1 ELSE 0 END) AS weak,"
                           " SUM(CASE WHEN due <= ? THEN 1 ELSE 0 END) AS due FROM srs_items WHERE user_id = ? AND subject_id = ?",
                           (t, user_id, sid)).fetchone()) or {}
    steps = row(conn.execute("SELECT COUNT(*) AS n, COUNT(p.step_idx) AS done FROM steps s JOIN lessons l ON l.id = s.lesson_id"
                             " LEFT JOIN progress p ON p.lesson_id = s.lesson_id AND p.step_idx = s.idx AND p.user_id = ?"
                             " WHERE l.subject_id = ?", (user_id, sid)).fetchone()) or {}
    days = _days(conn, user_id, sid, t, tz)
    exams = _exams(conn, user_id, sid)
    top = ranked[:6]
    fresh = [x for x in stats.values() if not x["steps"] and x["level"] == min((y["level"] for y in stats.values()), default=0)]
    return {
        "subject": subj["title"],
        "consent": bool(u.get("consent_analytics")),
        "top": top,
        "topics_total": len(stats),
        "mistakes": mistakes,
        "slow": _slow_steps(conn, user_id, sid) if u.get("consent_analytics") else [],
        "srs": {"n": srs.get("n") or 0, "weak": srs.get("weak") or 0, "due": srs.get("due") or 0},
        "steps": {"n": steps.get("n") or 0, "done": steps.get("done") or 0},
        "days": days,
        "minutes14": sum(d["study"] + d["practice"] for d in days),
        "exams": exams,
        "plan": _plan(top[:4] or [dict(x, title="Нова лекција: " + x["title"]) for x in fresh[:4]],
                      u.get("weekly_goal_min") or 0, srs.get("due") or 0, t, tz),
        "peers": peers(conn, user_id, sid),
    }


# ─────────────────────────────────────────────────────────── ти и колегите / врсниците

MIN_PEOPLE = 3      # помалку луѓе: ништо не се покажува, за да не може да се препознае некој


def _dontknow(conn, owner, keys):
    """Колку од оценките на картичките (од чекорите на курсот) се „не знаев“ (0): (нули, вкупно)."""
    zero = total = 0
    for key, reviews in conn.execute("SELECT key, reviews FROM srs_items WHERE user_id = ?", (owner,)):
        if key not in keys:
            continue
        try:
            rs = json.loads(reviews or "[]")
        except ValueError:
            continue
        for r in rs:
            if isinstance(r, list) and len(r) > 1:
                total += 1
                zero += r[1] == 0
    return zero, total


def peers(conn, user_id, sid):
    """Анонимна споредба со другите што ги учат истите лекции (копии од „Библиотека“ со ист store_id).
    Само просеци, без имиња; се покажува само ако има барем MIN_PEOPLE луѓе што учеле."""
    mine = rows(conn.execute("SELECT id, title, store_id, total_steps FROM lessons WHERE subject_id = ? AND store_id IS NOT NULL"
                             " AND total_steps > 0 ORDER BY id", (sid,)))
    if not mine:
        return {"n": 0, "shared": False}
    people, lessons, keys = {}, [], {}
    for l in mine:
        per = {}
        for lid, owner in conn.execute("SELECT l.id, s.owner_id FROM lessons l JOIN subjects s ON s.id = l.subject_id"
                                       " WHERE l.store_id = ? AND l.total_steps > 0", (l["store_id"],)).fetchall():
            if owner is None:
                continue
            done = conn.execute("SELECT COUNT(*) FROM progress WHERE user_id = ? AND lesson_id = ?", (owner, lid)).fetchone()[0]
            secs = conn.execute("SELECT COALESCE(SUM(end_at - start_at), 0) FROM events WHERE user_id = ? AND lesson_id = ? AND kind = 'step'",
                                (owner, lid)).fetchone()[0]
            p = per.setdefault(owner, {"done": 0, "secs": 0, "lessons": set()})
            p["done"], p["secs"] = max(p["done"], done), p["secs"] + secs
            p["lessons"].add(lid)
        for owner, p in per.items():
            q = people.setdefault(owner, {"done": 0, "total": 0, "secs": 0})
            q["done"] += min(p["done"], l["total_steps"])
            q["total"] += l["total_steps"]
            q["secs"] += p["secs"]
        lessons.append((l, per))
        for st in conn.execute("SELECT idx, title, file, page FROM steps WHERE lesson_id = ?", (l["id"],)):
            keys[f"{st['file'] or ''}|{st['page'] or 0}|{st['title']}"] = (l, st["idx"], st["title"])
    active = {o for o, q in people.items() if q["done"] or q["secs"]}
    others = [o for o in active if o != user_id]
    if len(active | {user_id}) < MIN_PEOPLE or not others:
        return {"n": len(active | {user_id}), "shared": True, "need": MIN_PEOPLE}

    def pct(q):
        return round(100 * q["done"] / q["total"]) if q["total"] else 0
    me = people.get(user_id) or {"done": 0, "total": sum(l["total_steps"] for l, _ in lessons), "secs": 0}
    o_pct = [pct(people[o]) for o in others]
    o_min = [people[o]["secs"] / 60 for o in others if people[o]["secs"]]
    dk = {o: _dontknow(conn, o, keys) for o in active | {user_id}}
    o_dk = [100 * z / n for o, (z, n) in dk.items() if o != user_id and n]
    rows_out = []
    for l, per in lessons:
        op = [100 * min(per[o]["done"], l["total_steps"]) / l["total_steps"] for o in others if o in per]
        om = [per[o]["secs"] / 60 for o in others if o in per and per[o]["secs"]]
        m = per.get(user_id) or {"done": 0, "secs": 0}
        rows_out.append({"title": l["title"], "me": round(100 * min(m["done"], l["total_steps"]) / l["total_steps"]),
                         "avg": round(sum(op) / len(op)) if op else None, "me_min": round(m["secs"] / 60),
                         "avg_min": round(sum(om) / len(om)) if om else None, "n": len([o for o in per if o in active])})
    # најтешко за сите: „не знаев“ на картичките и погрешни одговори во модулите и задачите (табелата answers)
    hard = {}
    for key, (l, idx, title) in keys.items():
        zero = total = who = 0
        for o in active:
            z, n = _dontknow(conn, o, {key: 1})
            zero, total, who = zero + z, total + n, who + (n > 0)
        if who >= MIN_PEOPLE and total:
            hard[(l["id"], idx)] = {"title": title, "lesson": l["title"], "rate": round(100 * zero / total), "why": "„Не знаев“ на картичката"}
    for l, per in lessons:
        ids = [lid for o in per.values() for lid in o["lessons"]]
        if not ids:
            continue
        q = ",".join("?" * len(ids))
        for idx, nr, nw in conn.execute(f"SELECT step_idx, SUM(n_right), SUM(n_wrong) FROM answers WHERE lesson_id IN ({q}) GROUP BY step_idx", ids):
            if (nr or 0) + (nw or 0) >= 5:
                rate = round(100 * nw / (nr + nw))
                k = (l["id"], idx)
                if rate > hard.get(k, {}).get("rate", -1):
                    st = conn.execute("SELECT title FROM steps WHERE lesson_id = ? AND idx = ?", (l["id"], idx)).fetchone()
                    hard[k] = {"title": st[0] if st else f"чекор {idx + 1}", "lesson": l["title"], "rate": rate, "why": "погрешни одговори"}
    return {
        "n": len(active | {user_id}), "shared": True,
        "me": {"pct": pct(me), "min": round(me["secs"] / 60), "dontknow": round(100 * dk[user_id][0] / dk[user_id][1]) if dk[user_id][1] else None},
        "avg": {"pct": round(sum(o_pct) / len(o_pct)), "min": round(sum(o_min) / len(o_min)) if o_min else None,
                "dontknow": round(sum(o_dk) / len(o_dk)) if o_dk else None},
        "ahead": round(100 * sum(1 for x in o_pct if x < pct(me)) / len(o_pct)),
        "lessons": rows_out,
        "hard": sorted((h for h in hard.values() if h["rate"] >= 20), key=lambda h: -h["rate"])[:4],
    }


# ─────────────────────────────────────────────────────────── време по чекор (со согласност)

_SEEN = {}  # (user, subject) → (lesson_id, step_idx, од кога)


def track_step(ctx, index):
    """Повикано кога курсорот се менува: времето на претходниот чекор оди во дневникот како `step`."""
    if not ctx.lesson or not ctx.subj:
        return
    key, t = (ctx.uid, ctx.subj["id"]), now()
    prev = _SEEN.get(key)
    act = ctx.u.get("activity") or {}
    if (prev and prev[0] == ctx.lesson["id"] and prev[1] != index and ctx.u.get("consent_analytics")
            and act.get("kind") in ("study", "practice") and 5 <= t - prev[2] <= 1800):
        ctx.conn.execute("INSERT INTO events (user_id, subject_id, kind, start_at, end_at, tz, lesson_id, step_idx) VALUES (?, ?, 'step', ?, ?, ?, ?, ?)",
                         (ctx.uid, ctx.subj["id"], prev[2], t, local_tz(), prev[0], prev[1]))
    _SEEN[key] = (ctx.lesson["id"], index, t)
