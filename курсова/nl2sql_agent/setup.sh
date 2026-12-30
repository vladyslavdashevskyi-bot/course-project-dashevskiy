#!/usr/bin/env bash
# Встановлення на Linux / macOS
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
$PY --version
[ -x .venv/bin/python ] || $PY -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.txt || echo "УВАГА: пакети не встановлено; ядро працює і без них"
.venv/bin/python build_db.py
if command -v ollama >/dev/null; then ollama pull phi4-mini; else echo "Встановіть Ollama: https://ollama.com/download"; fi
.venv/bin/python check_env.py || true
echo "Далі: ./run.sh chat | ./run.sh eval | ./run.sh jupyter | ./run.sh tests"
