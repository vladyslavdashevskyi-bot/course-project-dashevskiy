#!/usr/bin/env bash
cd "$(dirname "$0")"
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
cmd=${1:-chat}; shift || true
case "$cmd" in
  chat)    $PY chat.py "$@" ;;
  eval)    $PY evaluate.py "$@" ;;
  jupyter) $PY -m jupyterlab notebooks/nl2sql_demo.ipynb ;;
  tests)   $PY -m unittest discover -v tests ;;
  *) echo "Використання: ./run.sh [chat|eval|jupyter|tests] [аргументи]" ;;
esac
