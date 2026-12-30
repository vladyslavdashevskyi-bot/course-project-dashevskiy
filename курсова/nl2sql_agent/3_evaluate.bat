@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY (where py >nul 2>nul && set "PY=py -3")
if not defined PY set "PY=python"
echo Оцінювання: базова лінія проти агента на наборах A (40) і B (20) запитань.
echo Результати зберігаються після кожного запитання; перерваний запуск продовжується тією самою командою.
%PY% evaluate.py %*
pause
