#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
    echo "Creando entorno virtual .venv..."
    python3 -m venv .venv
fi

".venv/bin/python" -m pip install --upgrade pip >/dev/null
".venv/bin/pip" install -r requirements.txt

exec ".venv/bin/python" main.py "$@"
