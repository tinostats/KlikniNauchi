# Кликни Научи

Веб-апликација за учење: лекции со извор „книга, стр. N“, интерактивни модули, писмено и усно тестирање, повторување според грешките. Проект за АЈ ХАК – VEZILKA Hackathon 2026.

## Увоз на постоечките предмети

Ги чита `.study/` папките од PdfCraft Study (само читање, оригиналите не се менуваат) и прави `data/app.db`:

```bash
python3 scripts/import_study.py
```

Само стандарден Python, без `pip install`. Базата се прави одново секој пат. Друг предмет:

```bash
python3 scripts/import_study.py --subject "/патека/до/предметот::Наслов::faculty"
```

`data/` не оди во git: во базата се личните податоци за учење.

## Сервер (FastAPI)

Еднаш, на лаптопот (не на SSD-то):

```bash
python3 -m venv ~/.local/share/klikni-nauchi/venv
source ~/.local/share/klikni-nauchi/venv/bin/activate
pip install -r backend/requirements.txt
```

Пуштање: `bash backend/run.sh`, па `http://localhost:8000/docs`. Договорот за фронтендот е во [docs/API.md](docs/API.md).

## Апликацијата

`bash backend/run.sh`, па **http://localhost:8000**. Тоа е придружната апликација од PdfCraft Study (`backend/web/companion.html`), со истиот изглед и часовник, плус Library, Store и Profile. Податоците доаѓаат од базата преку `/api/state` и `/api/cmd` (`backend/app/study.py`); оригиналните папки `.study` не се менуваат.

Разговорот користи Claude (локален `claude -p`) или VEZILKA (`.env`: `VEZILKA_BASE_URL`, `VEZILKA_API_KEY`, `VEZILKA_MODEL`), според изборот во Profile.

## Структура

```
db/schema.sql            шема на базата
scripts/import_study.py  увоз од PdfCraft Study
backend/app/             FastAPI: study.py (апликацијата), providers.py (модели), repo.py (REST)
backend/web/             companion.html и print.html од PdfCraft Study
```

Забелешка: SSD-то е exFAT, па `venv` и `node_modules` стојат на лаптопот (`~/.local/share/klikni-nauchi/`).
