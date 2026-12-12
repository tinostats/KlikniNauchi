# Кликни Научи: еден контејнер (FastAPI го служи и фронтендот, backend/web/companion.html).
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils ffmpeg espeak-ng curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt edge-tts yt-dlp
COPY . .
ENV DATA_DIR=/app/data \
    WORK_DIR=/app/data/work \
    DEFAULT_PROVIDER=vezilka \
    GUEST_DEMO=1 \
    PORT=8000 \
    PYTHONUNBUFFERED=1
CMD ["sh", "-c", "exec uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
