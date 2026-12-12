# Кликни Научи на RepoRun (Linux). Сè со VEZILKA: Claude Code и локалниот Whisper (torch) не се во сликата.
FROM python:3.12-slim

# ffmpeg: звук од предавањата; poppler-utils: pdftotext и pdftoppm (OCR на скенирани страници)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt yt-dlp
COPY db db
COPY backend backend

ENV DATA_DIR=/app/data WORK_DIR=/app/data/work PYTHONUNBUFFERED=1
WORKDIR /app/backend
# празна база при прво пуштање: табелите ги прави migrate() при старт
CMD ["sh", "-c", "mkdir -p /app/data && touch /app/data/app.db && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
