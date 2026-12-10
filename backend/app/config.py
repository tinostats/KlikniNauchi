"""Поставки од `.env` (во коренот на репото) и од околината. Без надворешни пакети."""
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _load_env(path: Path) -> None:
    """Едноставен читач на `.env`: KEY=вредност по ред, # за коментар. Околината има предност."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env(REPO / ".env")

DATA_DIR = Path(os.environ.get("DATA_DIR", REPO / "data"))
DB_PATH = Path(os.environ.get("DB_PATH", DATA_DIR / "app.db"))

# Демото има еден корисник (оној што го направи увозот). Најава доаѓа подоцна.
USER_ID = int(os.environ.get("USER_ID", "1"))

# Адреси од кои фронтендот смее да праќа барања (Vite dev сервер).
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]

DEFAULT_PROVIDER = os.environ.get("DEFAULT_PROVIDER", "claude")
VEZILKA_BASE_URL = os.environ.get("VEZILKA_BASE_URL", "")
VEZILKA_API_KEY = os.environ.get("VEZILKA_API_KEY", "")
VEZILKA_MODEL = os.environ.get("VEZILKA_MODEL", "")
