#!/usr/bin/env bash
# Го пушта серверот. Пушти со: bash backend/run.sh   (exFAT не чува дозволи за извршување)
set -euo pipefail
VENV="${VENV:-$HOME/.local/share/klikni-nauchi/venv}"
cd "$(dirname "$0")"
[ -f "$VENV/bin/activate" ] || { echo "!! Нема venv во $VENV. Види README.md."; exit 1; }
source "$VENV/bin/activate"
[ -f ../data/app.db ] || { echo "!! Нема data/app.db. Прво: python3 scripts/import_study.py"; exit 1; }
exec uvicorn app.main:app --reload --host "${HOST:-127.0.0.1}" --port "${PORT:-8000}"
