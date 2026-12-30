@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
echo ============================================================
echo   Встановлення NL2SQL-агента (Windows)
echo ============================================================
echo.
echo [1/5] Пошук Python 3.9+ ...
set "BASEPY="
where py >nul 2>nul && set "BASEPY=py -3"
if not defined BASEPY (where python >nul 2>nul && set "BASEPY=python")
if not defined BASEPY (
  echo Python не знайдено. Встановіть Python 3.12 з https://www.python.org/downloads/
  echo ^(під час встановлення позначте "Add python.exe to PATH"^) і запустіть цей файл ще раз.
  pause
  exit /b 1
)
%BASEPY% --version
echo.
echo [2/5] Віртуальне середовище .venv та пакети для графіків і Jupyter ...
if not exist ".venv\Scripts\python.exe" %BASEPY% -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo УВАГА: пакети не встановлено ^(немає інтернету?^). Ядро агента працює і без них.
)
echo.
echo [3/5] База даних data\catalog.db ...
".venv\Scripts\python.exe" build_db.py
echo.
echo [4/5] Модель phi4-mini в Ollama ...
where ollama >nul 2>nul
if errorlevel 1 (
  echo Ollama не знайдено. Встановіть з https://ollama.com/download і виконайте:  ollama pull phi4-mini
) else (
  ollama pull phi4-mini
)
echo.
echo [5/5] Перевірка середовища ...
".venv\Scripts\python.exe" check_env.py
echo.
echo Далі: 2_chat.bat -- діалог з агентом, 3_evaluate.bat -- оцінювання, 4_jupyter.bat -- ноутбук.
pause
