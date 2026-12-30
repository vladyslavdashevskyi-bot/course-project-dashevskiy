@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\jupyter-lab.exe" (
  ".venv\Scripts\jupyter-lab.exe" notebooks\nl2sql_demo.ipynb --ServerApp.use_redirect_file=False
) else (
  jupyter lab notebooks\nl2sql_demo.ipynb --ServerApp.use_redirect_file=False
)
pause
