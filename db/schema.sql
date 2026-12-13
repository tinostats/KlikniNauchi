-- Кликни Научи: шема на базата (SQLite).
-- Ја користат scripts/import_study.py и серверот (backend/).
-- JSON колоните се текст со JSON; времињата се Unix секунди.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    username      TEXT,                              -- за најава, со мали букви; празно = уште нема сметка (корисникот од увозот)
    password      TEXT,                              -- „сол$scrypt“, хексадецимално
    email         TEXT,                              -- само се чува
    level         TEXT NOT NULL DEFAULT 'faculty',   -- faculty | high | primary
    consent_analytics INTEGER NOT NULL DEFAULT 0,
    provider      TEXT NOT NULL DEFAULT 'vezilka',   -- vezilka | claude
    created_at    INTEGER NOT NULL,
    current_subject_id INTEGER,                      -- предметот отворен во апликацијата
    study_active  INTEGER NOT NULL DEFAULT 1,        -- „study mode“ од PdfCraft
    terms_accepted INTEGER NOT NULL DEFAULT 0,
    weekly_goal_min INTEGER NOT NULL DEFAULT 0,
    settings      TEXT,                              -- JSON: lesson_model, chat_model, review_model, calendar_all
    activity      TEXT                               -- JSON: тајмерот што тече {kind, start, tz, subject_id, exam}
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash    TEXT PRIMARY KEY,                  -- SHA-256 од токенот во колачето
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    id            INTEGER PRIMARY KEY,
    slug          TEXT NOT NULL UNIQUE,
    title         TEXT NOT NULL,
    level         TEXT NOT NULL DEFAULT 'faculty',
    grade         INTEGER,                           -- одделение (основно 1–9) или година (средно 1–4)
    source        TEXT NOT NULL DEFAULT 'user',      -- store | user
    owner_id      INTEGER REFERENCES users(id),
    folder        TEXT,                              -- оригиналната папка (само за читање)
    main_file     TEXT,                              -- главен извор, релативно на folder
    style_rules   TEXT,                              -- notes.md: правила, мапа на извори, испити
    program       TEXT,                              -- JSON: прочитаната наставна програма (БРО) или силабус: подрачја → содржини → стандарди
    toc_mode      TEXT,                              -- содржината: program (по програмата) | lit (по литературата); празно = по нивото
    goals         TEXT,                              -- неформална едукација: JSON [id од announcements], целите на предметот
    from_subject_id INTEGER,                         -- направен со земање од Store: предметот на авторот
    store_id      TEXT,                              -- иста за објавениот предмет (Library) и сите негови копии од Store (store.py)
    store         TEXT,                              -- JSON {title, about, at}: објавен е; празно = не е
    created_at    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS materials (
    id            INTEGER PRIMARY KEY,
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL,                     -- literature | recording | test | slides | program | other
    path          TEXT NOT NULL,                     -- релативно на subjects.folder
    title         TEXT NOT NULL,
    public        INTEGER NOT NULL DEFAULT 0,        -- 1 = смее линк до документот
    citation      TEXT,                              -- „книга X“, за скриени извори
    role          TEXT,                              -- за програма: official (БРО / силабус) | school (школска, дополнителна)
    data          TEXT,                              -- JSON: прочитаната програма
    UNIQUE (subject_id, path)
);

CREATE TABLE IF NOT EXISTS topics (
    id            INTEGER PRIMARY KEY,
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    file          TEXT,                              -- PDF од чија содржина доаѓа
    title         TEXT NOT NULL,
    page          INTEGER,
    page_end      INTEGER,                           -- последна страница (вклучително), ако е позната
    level         INTEGER NOT NULL DEFAULT 0,
    ord           INTEGER NOT NULL,
    exam_count    INTEGER NOT NULL DEFAULT 0         -- колку пати паднало на испит (од чекорите)
);

CREATE TABLE IF NOT EXISTS lessons (
    id            INTEGER PRIMARY KEY,
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    status        TEXT NOT NULL,                     -- active | archived
    origin        TEXT,                              -- од каде е увезена (релативна патека во .study)
    background    TEXT,                              -- JSON листа
    exam_summary  TEXT,                              -- JSON листа
    parts         TEXT NOT NULL,                     -- JSON: [{title, background}] по под-лекција
    total_steps   INTEGER NOT NULL,
    complete      INTEGER NOT NULL DEFAULT 0,        -- 1 = завршена до крај, 0 = оставена настрана
    cursor        TEXT,                              -- JSON {lesson, step}
    lang          TEXT,                              -- јазикот на лекцијата (study.LANGS); празно = македонски
    store_id      TEXT,                              -- иста за лекцијата и сите нејзини копии од Store (store.py)
    store         TEXT,                              -- JSON {title, about, at}: објавена е; празно = не е
    author_id     INTEGER REFERENCES users(id),      -- само за копија од Store: кој ја направил (за своја: subjects.owner_id)
    created_at    INTEGER,
    finished_at   INTEGER
);

CREATE TABLE IF NOT EXISTS steps (
    id            INTEGER PRIMARY KEY,
    lesson_id     INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
    idx           INTEGER NOT NULL,                  -- глобален индекс во лекцијата (како progress.json)
    part          INTEGER NOT NULL,                  -- која под-лекција
    title         TEXT NOT NULL,
    kind          TEXT,                              -- definition | theorem | proof | example | exercise | note
    file          TEXT,                              -- изворот (релативно на папката на предметот)
    page          INTEGER,
    note          TEXT,                              -- кратко, за картичката
    explain       TEXT,                              -- markdown + LaTeX
    links         TEXT,                              -- JSON [{label, file, page}]
    module        TEXT,                              -- име на интерактивен модул
    code          TEXT,                              -- JSON задача со код {language, starter, solution, tests: 3 × {input, output}}; третиот тест е скриен
    video         TEXT,                              -- JSON [{lecture, start, end, label}]
    exam          TEXT,                              -- JSON {count, note, refs}
    standard      TEXT,                              -- стандарди од програмата што ги покрива: „1.4.2, 1.4.3“
    topic_id      INTEGER REFERENCES topics(id),
    UNIQUE (lesson_id, idx)
);

CREATE TABLE IF NOT EXISTS progress (
    user_id       INTEGER NOT NULL REFERENCES users(id),
    lesson_id     INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
    step_idx      INTEGER NOT NULL,
    done_at       INTEGER,
    PRIMARY KEY (user_id, lesson_id, step_idx)
);

-- Колку пати прашањето е погодено и згрешено, кај сите што ја учат лекцијата; без податок кој одговорил.
CREATE TABLE IF NOT EXISTS answers (
    lesson_id     INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,   -- лекцијата на авторот, и за одговори во копиите
    step_idx      INTEGER NOT NULL,
    question      TEXT NOT NULL DEFAULT '',          -- прашањето од квизот во модулот; празно = задачата со код на чекорот
    n_right       INTEGER NOT NULL DEFAULT 0,
    n_wrong       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (lesson_id, step_idx, question)
);

CREATE TABLE IF NOT EXISTS modules (
    id            INTEGER PRIMARY KEY,
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,                     -- на пр. operacii.html
    title         TEXT,
    html          TEXT NOT NULL,
    UNIQUE (subject_id, name)
);

CREATE TABLE IF NOT EXISTS lectures (
    id            INTEGER PRIMARY KEY,
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    num           TEXT NOT NULL,
    title         TEXT NOT NULL,
    file          TEXT,                              -- видеото, релативно на папката
    duration      INTEGER,
    source_url    TEXT,
    transcript    TEXT,                              -- „[mm:ss] текст“ по ред
    UNIQUE (subject_id, num)
);

CREATE TABLE IF NOT EXISTS tests (
    id            INTEGER PRIMARY KEY,
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    ext_id        TEXT,                              -- id од exams/<id>/
    title         TEXT NOT NULL,
    kind          TEXT NOT NULL DEFAULT 'mock',      -- mock | past | k1 | k2 | exam | quarter | semester | thematic
    mode          TEXT NOT NULL DEFAULT 'written',   -- written | oral
    source        TEXT,
    duration_min  INTEGER,
    max_points    REAL,
    tasks         TEXT NOT NULL,                     -- JSON [{n, text, points, like}]
    answer_key    TEXT,                              -- JSON [{n, answer, solution, scoring}]
    created_at    INTEGER,
    UNIQUE (subject_id, ext_id)
);

CREATE TABLE IF NOT EXISTS attempts (
    id            INTEGER PRIMARY KEY,
    test_id       INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    started_at    INTEGER,
    finished_at   INTEGER,
    spent_min     INTEGER,
    answers       TEXT,                              -- JSON: [{n, text, transcript}] или слики
    answer_images TEXT,                              -- JSON листа патеки (релативно на папката)
    score         REAL,
    max_points    REAL,
    grade         TEXT,
    review        TEXT                               -- JSON: целиот преглед
);

CREATE TABLE IF NOT EXISTS mistakes (
    id            INTEGER PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    topic_id      INTEGER REFERENCES topics(id),
    title         TEXT,                              -- насловот на задачата или чекорот
    description   TEXT NOT NULL,
    advice        TEXT,
    source        TEXT NOT NULL,                     -- test | lesson | srs
    source_id     INTEGER,                           -- attempts.id и сл.
    points_lost   REAL,
    created_at    INTEGER
);

CREATE TABLE IF NOT EXISTS srs_items (
    id            INTEGER PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    key           TEXT NOT NULL,
    title         TEXT NOT NULL,
    kind          TEXT,
    note          TEXT,
    explain       TEXT,
    file          TEXT,
    page          INTEGER,
    video         TEXT,
    box           INTEGER NOT NULL DEFAULT 0,
    due           INTEGER,
    reviews       TEXT,                              -- JSON [[ts, оценка], ...]
    source        TEXT,
    topic_id      INTEGER REFERENCES topics(id),
    UNIQUE (user_id, subject_id, key)
);

CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    subject_id    INTEGER REFERENCES subjects(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL,                     -- study | practice | lesson_open | step | test_start | answer | lesson_archived
    start_at      INTEGER NOT NULL,
    end_at        INTEGER,
    tz            INTEGER NOT NULL DEFAULT 3600,     -- поместување од UTC во секунди, кога е запишано
    lesson_id     INTEGER REFERENCES lessons(id),
    step_idx      INTEGER,
    label         TEXT,
    data          TEXT                               -- JSON
);

CREATE TABLE IF NOT EXISTS chats (
    id            INTEGER PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    me            INTEGER NOT NULL,                  -- 1 = ученикот, 0 = моделот
    text          TEXT NOT NULL,
    ts            INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS subject_state (
    user_id       INTEGER NOT NULL REFERENCES users(id),
    subject_id    INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    chat_session  TEXT,                              -- Claude сесија за продолжување на разговорот
    register      INTEGER NOT NULL DEFAULT 0,        -- јазик на објаснувањата: −1 поедноставно, 0 за возраста, +1 постручно
    PRIMARY KEY (user_id, subject_id)
);

-- Објави: конкурси за упис и пракси (backend/app/announcements.py ги внесува при пуштање)
CREATE TABLE IF NOT EXISTS announcements (
    id                 INTEGER PRIMARY KEY,
    institution        TEXT NOT NULL,
    institution_type   TEXT NOT NULL,                -- high_school | university | internship
    faculty            TEXT,
    title              TEXT NOT NULL,
    academic_year      TEXT,
    cycle              TEXT,
    conditions         TEXT,                         -- кој може да се пријави
    knowledge          TEXT,                         -- што треба да се знае / се бодува
    required_documents TEXT,
    application_start  TEXT,                         -- ISO датум; празно = непознато
    application_end    TEXT,
    application_method TEXT,
    quotas             TEXT,
    tuition_fees       TEXT,
    details            TEXT,
    source_url         TEXT,
    checked_at         TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username);
CREATE INDEX IF NOT EXISTS idx_chats_subject ON chats(user_id, subject_id, id);
CREATE INDEX IF NOT EXISTS idx_steps_lesson   ON steps(lesson_id, idx);
CREATE INDEX IF NOT EXISTS idx_events_user    ON events(user_id, start_at);
CREATE INDEX IF NOT EXISTS idx_mistakes_topic ON mistakes(subject_id, topic_id);
CREATE INDEX IF NOT EXISTS idx_srs_due        ON srs_items(user_id, due);
