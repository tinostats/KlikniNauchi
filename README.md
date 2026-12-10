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

## Структура

```
db/schema.sql            шема на базата
scripts/import_study.py  увоз од PdfCraft Study
backend/                 FastAPI (дел 2)
frontend/                React + Vite (дел 3)
```

Забелешка: SSD-то е exFAT, па `venv` и `node_modules` стојат на лаптопот (`~/.local/share/klikni-nauchi/`).
