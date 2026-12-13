"""Јавно демо на серверот: почетна база, пробна сметка без регистрација, курсевите како обичен HTML и качување материјали.

- `prepare()`  празен сервер ја добива seed/app.db; папките `@data/...` во неа стануваат патеки во DATA_DIR.
- `new_guest()` посетител без сметка: нова „Гостин“ сметка со копија од демо-курсевите (како „Земи“ од Библиотеката).
- `/javno`     курсевите и лекциите како HTML без JavaScript, за оценувачи и пребарувачи.
- `/admin`     качување на материјалите (tar) во DATA_DIR, само со ADMIN_KEY.
"""
import hashlib
import html
import os
import secrets
import shutil
import sqlite3
import tarfile
import time
from collections import defaultdict, deque

from . import config, store, study
from .db import row, rows

GUEST_PREFIX = "gost-"
SEED_FOLDER = "@data/"


# ─────────────────────────────────────────────── почетна база

def prepare():
    """Пред migrate: ако базата ја нема, се зема seed-от. Секогаш: `@data/…` → вистинска патека во DATA_DIR."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if config.SEED_DB.exists():
        mark = config.DATA_DIR / ".seed-hash"
        h = hashlib.sha256(config.SEED_DB.read_bytes()).hexdigest()
        # нова seed-база во репото + RESEED=1 во околината: базата на серверот се заменува (пробните сметки се губат)
        fresh = not config.DB_PATH.exists() or (os.environ.get("RESEED") == "1" and mark.exists() and mark.read_text() != h)
        if fresh:
            part = config.DB_PATH.with_name(config.DB_PATH.name + ".part")
            shutil.copy2(config.SEED_DB, part)
            part.replace(config.DB_PATH)
            mark.write_text(h)
    if not config.DB_PATH.exists():
        return
    conn = sqlite3.connect(config.DB_PATH)
    try:
        base = str(config.DATA_DIR).rstrip("/") + "/"
        conn.execute("UPDATE subjects SET folder = ? || substr(folder, ?) WHERE folder LIKE ?",
                     (base, len(SEED_FOLDER) + 1, SEED_FOLDER + "%"))
        conn.commit()
    finally:
        conn.close()


# ─────────────────────────────────────────────── пробна сметка

def libraries(conn):
    """Демо-курсевите: објавените предмети на сметката „Кликни Научи“, по редот на додавање."""
    return [r[0] for r in conn.execute("SELECT store_id FROM subjects WHERE owner_id = ? AND store IS NOT NULL AND store_id IS NOT NULL"
                                       " ORDER BY id", (config.DEMO_OWNER,))]


def enabled(conn):
    return config.GUEST_DEMO and bool(libraries(conn))


def is_guest(conn, user_id):
    if user_id is None:
        return False
    r = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
    return bool(r and (r[0] or "").startswith(GUEST_PREFIX))


_recent = defaultdict(deque)
GUESTS_PER_HOUR = 30


def allowed(ip):
    """Најмногу GUESTS_PER_HOUR нови пробни сметки на час од една адреса (заштита од ботови)."""
    q, now = _recent[ip or "?"], time.time()
    while q and q[0] < now - 3600:
        q.popleft()
    if len(q) >= GUESTS_PER_HOUR:
        return False
    q.append(now)
    return True


def _same_active(conn, store_id, slug):
    """Отворена е истата лекција како кај авторот (последната, најдобрата), не најстарата."""
    best = conn.execute("SELECT l.store_id FROM lessons l JOIN subjects s ON s.id = l.subject_id"
                        " WHERE s.store_id = ? AND s.owner_id = ? AND l.status = 'active'", (store_id, config.DEMO_OWNER)).fetchone()
    copy = conn.execute("SELECT l.id, l.subject_id FROM lessons l JOIN subjects s ON s.id = l.subject_id WHERE s.slug = ? AND l.store_id = ?",
                        (slug, best[0])).fetchone() if best else None
    if copy:
        conn.execute("UPDATE lessons SET status = 'archived' WHERE subject_id = ? AND status = 'active' AND id != ?", (copy[1], copy[0]))
        conn.execute("UPDATE lessons SET status = 'active', finished_at = NULL WHERE id = ?", (copy[0],))


def new_guest(conn):
    """→ id на нова пробна сметка со сите демо-курсеви; првиот курс е отворен."""
    uid = conn.execute("INSERT INTO users (name, username, provider, created_at) VALUES (?, ?, ?, ?)",
                       ("Гостин", GUEST_PREFIX + secrets.token_hex(5), config.DEFAULT_PROVIDER, int(time.time()))).lastrowid
    conn.commit()
    first = None
    for sid in libraries(conn):
        slug = store.take(conn, uid, sid)          # take отвора своја трансакција
        if slug:
            _same_active(conn, sid, slug)
        conn.commit()
        first = first or slug
    if first:
        study.command(conn, uid, {"cmd": "subject", "slug": first})
        conn.commit()
    return uid


# ─────────────────────────────────────────────── курсевите како HTML

CSS = """body{font-family:system-ui,'DejaVu Sans',sans-serif;max-width:860px;margin:28px auto;padding:0 16px;line-height:1.6;color:#1b1d24;background:#fafaf7}
a{color:#3b5bdb}h1{font-size:26px}h2{font-size:20px;margin-top:28px}h3{font-size:16px;margin:22px 0 4px}
.card{background:#fff;border:1px solid #e3e3dc;border-radius:12px;padding:14px 18px;margin:12px 0}
.muted{color:#6b6f7a;font-size:14px}.src{font-size:13px;color:#555;background:#f1f1ec;border-radius:6px;padding:1px 7px}
.step{border-left:3px solid #c9d2f5;padding:2px 0 2px 14px;margin:14px 0}.note{white-space:pre-wrap}
.top{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:center}
.btn{display:inline-block;background:#3b5bdb;color:#fff;border-radius:8px;padding:7px 14px;text-decoration:none}"""

LEVELS = {"faculty": "Факултет", "high": "Средно училиште", "primary": "Основно училиште", "informal": "Неформална едукација"}


def _page(title, body):
    return (f"<!DOCTYPE html><html lang='mk'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{html.escape(title)} · Кликни Научи</title><style>{CSS}</style></head><body>"
            f"<div class='top'><a href='/javno'>Кликни Научи · курсеви</a><a class='btn' href='/'>Отвори ја апликацијата →</a></div>"
            f"{body}<p class='muted' style='margin-top:40px'>Ова е текстуален преглед за читање без JavaScript. "
            f"Апликацијата (<a href='/'>/</a>) нуди модули, тестови, усно испрашување, повторување и анализа; без регистрација се отвора пробна сметка.</p>"
            f"</body></html>")


def _subjects(conn):
    return rows(conn.execute("SELECT * FROM subjects WHERE owner_id = ? AND store IS NOT NULL ORDER BY id", (config.DEMO_OWNER,)))


def _level(s):
    lv = LEVELS.get(s["level"] or "", "")
    return f"{lv}, {s['grade']}. одделение" if s["level"] == "primary" and s["grade"] else lv


def catalog(conn):
    items = []
    for s in _subjects(conn):
        lessons = rows(conn.execute("SELECT id, title, total_steps FROM lessons WHERE subject_id = ? AND total_steps > 0 ORDER BY id", (s["id"],)))
        lect = conn.execute("SELECT COUNT(*) FROM lectures WHERE subject_id = ?", (s["id"],)).fetchone()[0]
        lis = "".join(f"<li><a href='/javno/{s['id']}/{l['id']}'>{html.escape(l['title'])}</a> <span class='muted'>· {l['total_steps']} чекори</span></li>"
                      for l in lessons)
        items.append(f"<div class='card'><h2 style='margin-top:4px'>{html.escape(s['store']['title'])}</h2>"
                     f"<div class='muted'>{html.escape(_level(s))} · {len(lessons)} лекции · {lect} снимени предавања</div>"
                     f"{('<p>' + html.escape(s['store'].get('about') or '') + '</p>') if s['store'].get('about') else ''}<ul>{lis}</ul></div>")
    body = ("<h1>Курсеви</h1><p>Лекции направени од литературата на предметот: секој чекор има извор (книга и страница), "
            "објаснување, исечоци од снимените предавања и задачи.</p>" + ("".join(items) or "<p>Уште нема јавни курсеви.</p>"))
    return _page("Курсеви", body)


def _text(v):
    if isinstance(v, list):
        v = "\n".join(str(x.get("text", x)) if isinstance(x, dict) else str(x) for x in v)
    return html.escape(str(v or "")).strip()


def lesson_page(conn, subject_id, lesson_id):
    s = row(conn.execute("SELECT * FROM subjects WHERE id = ? AND owner_id = ? AND store IS NOT NULL", (subject_id, config.DEMO_OWNER)).fetchone())
    l = row(conn.execute("SELECT * FROM lessons WHERE id = ? AND subject_id = ?", (lesson_id, subject_id)).fetchone()) if s else None
    if not l:
        return None
    script = study.load_script(conn, l)
    out = [f"<p class='muted'><a href='/javno'>Курсеви</a> › {html.escape(s['store']['title'])}</p><h1>{html.escape(l['title'])}</h1>"]
    for p in script["lessons"]:
        if p["title"]:
            out.append(f"<h2>{html.escape(p['title'])}</h2>")
        for st in p["steps"]:
            src = f" <span class='src'>{html.escape(os.path.basename(st['file'] or ''))}, стр. {st['page']}</span>" if st.get("file") and st.get("page") else ""
            kind = f" <span class='muted'>({html.escape(st['kind'])})</span>" if st.get("kind") else ""
            note, explain = _text(st.get("note")), _text(st.get("explain"))
            code = " <span class='muted'>· задача со код и автоматска проверка</span>" if st.get("code") else ""
            out.append(f"<div class='step'><h3>{html.escape(st['title'] or '')}{kind}{src}{code}</h3>"
                       f"{f'<div class=note>{note}</div>' if note else ''}{f'<div class=note>{explain}</div>' if explain else ''}</div>")
    return _page(l["title"], "".join(out))


# ─────────────────────────────────────────────── качување материјали

def extract(tar_path):
    """Распакува tar во DATA_DIR; само обични фајлови и папки, без патеки надвор (tarfile filter='data'). → број фајлови"""
    n = 0
    with tarfile.open(tar_path) as t:
        members = [m for m in t.getmembers() if m.isfile() or m.isdir()]
        t.extractall(config.DATA_DIR, members=members, filter="data")
        n = sum(m.isfile() for m in members)
    return n


ADMIN_PAGE = """<!DOCTYPE html><html lang="mk"><head><meta charset="utf-8"><title>Кликни Научи · материјали</title>
<style>body{font-family:system-ui,sans-serif;max-width:640px;margin:40px auto;padding:0 16px}input,button{font-size:16px;margin:6px 0}
#bar{height:10px;background:#eee;border-radius:5px;overflow:hidden}#bar div{height:100%;width:0;background:#3b5bdb}</style></head><body>
<h1>Качување материјали</h1>
<p>Изберете <b>.tar</b> направен со <code>scripts/make_seed.py</code>. Се распакува во папката со податоци на серверот (постоечките фајлови со исто име се заменуваат).</p>
<p><input id="key" type="password" placeholder="ADMIN_KEY" size="40"></p>
<p><input id="file" type="file" accept=".tar"></p>
<p><button id="go">Качи</button></p><div id="bar"><div></div></div><p id="msg"></p>
<script>
const CHUNK = 32 * 1048576;     // делови од 32 MB: прокси-серверот не пушта големи барања
document.getElementById("go").onclick = async () => {
  const f = document.getElementById("file").files[0], msg = document.getElementById("msg"), bar = document.querySelector("#bar div");
  if (!f) return msg.textContent = "Изберете фајл.";
  const key = document.getElementById("key").value, name = Date.now().toString(36);
  for (let off = 0; off < f.size || off === 0; off += CHUNK) {
    const end = Math.min(off + CHUNK, f.size), last = end >= f.size;
    let r;
    for (let tries = 0; tries < 4; tries++) {
      try {
        r = await fetch(`/api/admin/upload?name=${name}&offset=${off}&done=${last ? 1 : 0}`, {method: "PUT", headers: {"X-Admin-Key": key}, body: f.slice(off, end)});
        if (r.ok || r.status < 500) break;
      } catch (e) { r = null; }
      await new Promise(ok => setTimeout(ok, 2000));
    }
    if (!r || !r.ok) return msg.textContent = "Грешка " + (r ? r.status + ": " + await r.text() : "врската падна");
    bar.style.width = (100 * end / f.size) + "%";
    msg.textContent = last ? "Готово: " + await r.text() : Math.round(end / 1048576) + " / " + Math.round(f.size / 1048576) + " MB";
    if (last) break;
  }
};
</script></body></html>"""
