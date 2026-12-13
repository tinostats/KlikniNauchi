# API договор (дел 2)

Серверот е на `http://localhost:8000`. Сите патеки почнуваат со `/api`. Одговорите се JSON, освен модулите (HTML) и датотеките.
Живата документација со можност за пробување е на `http://localhost:8000/docs`.

Сите патеки бараат најава (колаче `kn_session`, 30 дена), освен `/`, `/katex/…`, `/api/health`, `/api/state` и најавата; без неа одговорот е `401`.
Секој корисник ги гледа само своите предмети; туѓите враќаат `404`. Предметите се бараат по `slug`:
`verojatnost-i-statistika`, `metrichki-prostori`, `finansiska-matematika`.

Грешки: `404 {"detail": "..."}`; `403 {"detail": "...", "citation": "книга X"}` кога материјалот не е јавен (тогаш покажи го цитатот наместо линк).

## Корисник

| Метод | Патека | Враќа |
| --- | --- | --- |
| POST | `/api/register` | тело `{username, email, password}`: нова сметка и најава → `204` + колаче; `400 {detail}` ако името е зафатено, е-поштата не е исправна или лозинката е под 8 знаци. Е-поштата само се чува. Првата сметка го презема корисникот од увозот, со неговите предмети |
| POST | `/api/login` | тело `{username, password}` → `204` + колаче, или `401 {detail}` |
| POST | `/api/logout` | одјава; го запира тајмерот „Учам“ / „Задачи“ |
| GET | `/api/health` | `{ok, provider, vezilka_configured}` |
| GET | `/api/me` | `{id, name, level, consent_analytics, provider}` |
| PATCH | `/api/me` | тело: било кое од `level` (faculty/high/primary/informal — неформална едукација), `provider` (vezilka/claude), `consent_analytics` (0/1), `name` |

## Теми и предмет

| Метод | Патека | Враќа |
| --- | --- | --- |
| GET | `/api/subjects` | листа предмети, секој со `counts` и `active_lesson` (ex. 1) |
| GET | `/api/subjects/{slug}` | истото за еден предмет + `main_file`, `has_notes` |
| GET | `/api/subjects/{slug}/topics` | Содржина: `[{id, title, page, page_end, level, exam_count, lessons:[{id,title}]}]` |
| GET | `/api/subjects/{slug}/lessons` | `[{id, title, status, total_steps, steps_done, parts:[наслови]}]`, активната прва |
| GET | `/api/subjects/{slug}/modules` | `[{name, title}]` |
| GET | `/api/subjects/{slug}/modules/{name}` | **HTML** на интерактивниот модул: стави го во `<iframe src=...>` |
| GET | `/api/subjects/{slug}/materials` | `[{id, kind, path, title, public, citation, linkable}]` |
| GET | `/api/subjects/{slug}/lectures` | `[{num, title, duration, has_video, has_transcript}]` |
| GET | `/api/subjects/{slug}/lectures/{num}` | `{num, title, duration, transcript}`; транскриптот е „[mm:ss] текст“ по ред |
| GET | `/api/subjects/{slug}/lectures/{num}/video` | видео датотеката |
| GET | `/api/subjects/{slug}/tests` | `[{id, title, kind, mode, max_points, n_tasks, has_key, best_score, attempts}]` |
| GET | `/api/subjects/{slug}/mistakes` | `[{title, description, advice, points_lost, topic, created_at}]` |
| GET | `/api/subjects/{slug}/srs?due=true` | картички за повторување (`due=true`: само доспеаните) |
| GET | `/api/subjects/{slug}/stats?days=60` | `[{day: "2026-11-10", study_min, practice_min}]` |

## Лекција

| Метод | Патека | Враќа |
| --- | --- | --- |
| GET | `/api/lessons/{id}` | целата лекција (ex. 2) |
| PUT | `/api/lessons/{id}/steps/{idx}/done` | чекорот е завршен |
| DELETE | `/api/lessons/{id}/steps/{idx}/done` | враќа на незавршен |
| PUT | `/api/lessons/{id}/cursor` | тело `{part, step}`: каде застанал ученикот |

Чекорот (`step`) има: `idx` (глобален, за done), `part`, `title`, `kind` (definition, theorem, proof, example, exercise, note: боја на картичката), `note` (кратко), `explain` (**markdown + LaTeX** со `$...$` и `$$...$$`: KaTeX), `links` `[{label, file, page}]`, `module` (име за iframe или null), `video` `[{lecture, start, end, label}]` (секунди во предавањето), `exam` `{count, note, refs:[{label, file, page}]}` (колку пати паднало на испит), `source` `{label: "verojatnost, стр. 14", material_id, linkable}`, `done`.

## Материјали и тестови

| Метод | Патека | Враќа |
| --- | --- | --- |
| GET | `/api/materials/{id}/file` | PDF-от (inline), или 403 со `citation` |
| GET | `/api/tests/{id}` | `{title, duration_min, max_points, tasks:[{n, text, points, like}]}`; `?key=true` додава `answer_key` |
| GET | `/api/tests/{id}/attempts` | `[{id, score, max_points, grade, spent_min, finished_at}]` |
| GET | `/api/attempts/{id}` | обидот + `review` `{score, grade, summary, strengths, weak, tasks:[{n, title, points, max, verdict, your_answer, mistakes, correct, advice}]}` |

Текстот на задачите и прегледот е markdown + LaTeX.

## Настани (следење на времето)

`POST /api/events` со тело `{kind, subject?, lesson_id?, step_idx?, start_at?, end_at?, label?, data?}`.
`kind`: `lesson_open`, `step`, `test_start`, `answer`, `study`, `practice`. Времињата се Unix секунди; без `start_at` се зема сега.

## Примери

**ex. 1** `GET /api/subjects` (еден елемент):

```json
{"id": 1, "slug": "verojatnost-i-statistika", "title": "Веројатност и статистика", "level": "faculty", "source": "user",
 "counts": {"lessons": 7, "steps": 205, "steps_done": 83, "modules": 33, "tests": 11, "materials": 59, "lectures": 23, "srs_due": 27},
 "active_lesson": {"id": 5, "title": "1.2–1.5 Простор на веројатност ..."}, "last_activity": 1796759799}
```

**ex. 2** `GET /api/lessons/5` (скратено):

```json
{"id": 5, "title": "1.2–1.5 Простор на веројатност ...", "status": "active", "subject_slug": "verojatnost-i-statistika",
 "background": ["..."], "exam_summary": ["..."], "total_steps": 32, "steps_done": 27, "cursor": {"lesson": 2, "step": 5},
 "parts": [{"title": "Множество елементарни настани и случајни настани", "background": ["..."],
   "steps": [{"idx": 0, "part": 0, "title": "Дефиниција 1.1: елементарен настан и Ω", "kind": "definition",
     "note": "...", "explain": "## Интуиција\n...", "links": [], "module": null,
     "video": [{"lecture": "01", "start": 4205.0, "end": 4470.0, "label": "..."}],
     "exam": {"count": 3, "note": "...", "refs": []},
     "source": {"label": "verojatnost, стр. 14", "material_id": 12, "linkable": true}, "done": true}]}]}
```

## Апликацијата (companion.html) — патеки што ги користи прозорецот

Ова не е REST за друг фронтенд, туку протоколот на придружната апликација (како `companion.rs` во PdfCraft):

| Патека | Што |
|---|---|
| `GET /api/state` | целата состојба за прозорецот (се повикува на ~700 ms); без најава само `{guest: true, login_first, …}` |
| `POST /api/cmd` | команда `{cmd, …}`: `goto`, `next`, `prev`, `tick`, `start`, `stop`, `activity`, `settings`, `subject`, `lesson`, `toc`, `ask`, `quick`, `exam_mock` (`type`, `topics`, `topic`, `oral`), `exam_past`, `exam_begin`, `exam_oral_answer` (`id`, `n`, `transcript`), `exam_submit`, `exam_review`, `exam_key`, `exam_delete`, `answer` (`index`, `question`, `right`: одговор во квизот од модулот; за јавна лекција процентот точни се гледа на прашањето, а за задача со код е во `code.rate`; процентот погрешни за цела лекција е `script.lessons[].mistakes`, `null` без одговори или за приватна), `rate_step`, `rate_card`, `card_delete`, `archive_*`, `set_aside`, `chat_clear`, `job_stop`, `job_continue` |
| `GET /api/exam/{id}` | колоквиум: задачи, клуч, ривју, прикачени решенија, `oral` = `[{n, transcript, audio}]` |
| `GET /api/announcements` | Објави: конкурси за упис и пракси (и без најава) → `{items: [{id, institution, institution_type, faculty, title, academic_year, cycle, conditions, knowledge, required_documents, application_start, application_end, application_method, quotas, tuition_fees, details, source_url, checked_at, status}], institutions: [{name, type, url}]}`; `institution_type`: high_school, university или internship; `status`: active, upcoming, expired или unknown. Неформална едукација: `POST /api/cmd {cmd: "subject_goals", ids: [id]}` ги поставува целите на предметот (до 10); тие се во `subject.goals` во состојбата и одат во промптовите за лекции и тестови |
| `GET /api/store` | објавеното (и без најава) → `{libraries: [{id, title, about, at, lessons: [име], steps, lectures, files, level, grade, author, mine, have}], lessons: [{id, title, about, at, parts, steps, tasks, modules, mistakes, subject, level, grade, author, mine, have}]}` |
| `GET /api/store/{id}` | што има внатре (и без најава) → `{lessons: [{title, mistakes, parts: [{title, steps: [{title, kind}]}]}], files: [фајл], lectures: [име]}` |
| `GET /api/lessons/{id}/publish` | за прозорецот „Објави во „Пребарај““ → `{title, about, author, published, shared: [фајл], hidden: [фајл]}` |
| `PUT /api/lessons/{id}/publish` `{title, about}` | објави ја својата лекција, или смени ѝ име и опис (земена од друг → 403) |
| `DELETE /api/lessons/{id}/publish` | повлечи ја од „Пребарај“; копиите остануваат |
| `GET`, `PUT`, `DELETE /api/subjects/{slug}/publish` | истото за цел предмет; `GET` враќа и `lessons: [име]` |
| `POST /api/store/{id}/take` | копија на лекцијата, или на сите лекции, содржината и програмата од предметот, со јавните материјали → `{slug}` на предметот кај најавениот; своја или веќе земена само се отвора |
| `POST /api/code/run` `{step, code}` | задача со код од активната лекција: едно компајлирање (godbolt.org, резерва wandbox.org), 3 теста → `{tests: [{ok, timeout, crash, got, stderr}]}` (за скриениот само `hidden` и дали поминал) или `{error}` од компајлерот |
| `POST /api/upload?exam=&name=` | слика/PDF од решение (телото е фајлот) |
| `POST /api/asr?exam=&n=` | снимка од микрофонот (webm/ogg/wav во телото) → `{text, engine, audio}`; со `exam`/`n` се чува кон одговорот |
| `POST /api/tts` `{text}` | Markdown со формули → аудио (wav/mp3); 404 `{text}` = нема глас на серверот, прочитај го `text` со гласот на прелистувачот |
| `GET /api/speech`, `POST /api/speech/warm` | состојба на говорните модели / вчитај ги однапред |
| `GET /api/analysis` | анализа за отворениот предмет: `top` (теми по приоритет со `why`), `mistakes`, `slow`, `srs`, `steps`, `days`, `exams`, `plan` |
| `GET /api/materials` | литература на отворениот предмет: `{subject, main, owner, items: [{path, title, kind, public, main, toc, steps, size}]}`; команди `main_file` `{path}` и `material_public` `{path, public}` |
| `POST /api/subjects/new` `{title}` | нов предмет (станува отворен) → `{slug}` |
| `POST /api/subjects/{slug}/upload?name=` | материјал за нов предмет (телото е фајлот) → `{path, kind}`; првиот PDF станува главен извор |
| `/m/…`, `/v/{n}`, `/t/{n}`, `/x/{id}/{name}`, `/f?path=`, `/p/{id}`, `/katex/…` | модули, видео и транскрипт од предавање, прикачено решение, материјал, печатење, KaTeX |

Термините за учење се во `settings.slots` (`[{d: 0–6 (пон = 0), t: "18:00", m: 60, s: slug|null}]`), се менуваат со `{cmd: "settings", key: "slots", value: […]}`.
