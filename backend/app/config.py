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

# Корисникот што го направи увозот: првата регистрација го презема, со неговите предмети и напредок.
USER_ID = int(os.environ.get("USER_ID", "1"))
# 1 = апликацијата почнува со најава; 0 = се гледа и без најава, а најава се бара кога ќе се користи нешто.
LOGIN_FIRST = os.environ.get("LOGIN_FIRST", "0") == "1"

# Јавно демо (сервер на хакатонот): посетител без сметка добива своја пробна сметка со демо-курсевите од Библиотеката.
GUEST_DEMO = os.environ.get("GUEST_DEMO", "0") == "1"
# Демо-курсевите: објавените предмети на овој корисник (сметката „Кликни Научи“ од seed-базата).
DEMO_OWNER = int(os.environ.get("DEMO_OWNER", "1"))
# Почетна база за празен сервер (seed/app.db во репото) и клуч за качување материјали на /admin; празно = /admin е исклучен.
SEED_DB = Path(os.environ.get("SEED_DB", REPO / "seed" / "app.db"))
ADMIN_KEY = os.environ.get("ADMIN_KEY", "")

# Адреси од кои фронтендот смее да праќа барања (Vite dev сервер).
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]

# Работни папки за Claude (лекции, колоквиуми, ривју): на лаптопот, не на exFAT SSD-то.
WORK_DIR = Path(os.path.expanduser(os.environ.get("WORK_DIR", "~/.local/share/klikni-nauchi/work")))
# KaTeX за формулите без интернет (PdfCraft го чува тука); ако го нема, од CDN.
KATEX_DIR = Path(os.path.expanduser(os.environ.get("KATEX_DIR", "~/.local/share/pdfcraft-study/katex")))

DEFAULT_PROVIDER = os.environ.get("DEFAULT_PROVIDER", "claude")
VEZILKA_BASE_URL = os.environ.get("VEZILKA_BASE_URL", "")
VEZILKA_API_KEY = os.environ.get("VEZILKA_API_KEY", "")
VEZILKA_MODEL = os.environ.get("VEZILKA_MODEL", "")
VEZILKA_ASR_URL = os.environ.get("VEZILKA_ASR_URL", "")    # на пр. {base}/audio/transcriptions
VEZILKA_ASR_MODEL = os.environ.get("VEZILKA_ASR_MODEL", "")
VEZILKA_TTS_URL = os.environ.get("VEZILKA_TTS_URL", "")    # на пр. {base}/audio/speech
VEZILKA_TTS_MODEL = os.environ.get("VEZILKA_TTS_MODEL", "")
VEZILKA_TTS_VOICE = os.environ.get("VEZILKA_TTS_VOICE", "")
# Резервен природен глас (Microsoft Edge, неофицијално преку пакетот edge-tts, бара интернет): „off“ за исклучување
EDGE_TTS_VOICE = os.environ.get("EDGE_TTS_VOICE", "mk-MK-MarijaNeural")
# Локален говор во текст: python со faster-whisper (и по можност torch+peft за VEZILKA Whisper).
ASR_PYTHON = os.environ.get("ASR_PYTHON", "")
ASR_MODEL = os.environ.get("ASR_MODEL", "")                # празно: VEZILKA Whisper ако може, инаку large-v3-turbo
ASR_DEVICE = os.environ.get("ASR_DEVICE", "auto")          # auto | gpu16 | gpu32 | cpu
