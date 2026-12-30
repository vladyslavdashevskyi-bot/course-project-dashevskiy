"""Перевірка середовища перед запуском (зручно виконати на новому ПК першим).

    python check_env.py           # перевірки без звернення до моделі
    python check_env.py --smoke   # плюс одне тестове запитання до агента
"""
import argparse
import importlib
import platform
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

OK, WARN, FAIL = "[ OK ]", "[УВАГА]", "[ПОМИЛКА]"


def main():
    from nl2sql.console import setup_console
    setup_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true", help="поставити агенту одне тестове запитання")
    args = ap.parse_args()
    problems = 0

    v = sys.version_info
    if v >= (3, 9):
        print(f"{OK} Python {platform.python_version()} ({sys.executable})")
    else:
        print(f"{FAIL} Python {platform.python_version()} -- потрібен 3.9 або новіший")
        problems += 1
    print(f"{OK} SQLite {sqlite3.sqlite_version}")

    for pkg, why in (("matplotlib", "графіки"), ("pandas", "таблиці в ноутбуці"),
                     ("jupyterlab", "Jupyter Lab")):
        try:
            mod = importlib.import_module(pkg)
            print(f"{OK} {pkg} {getattr(mod, '__version__', '')}")
        except ImportError:
            print(f"{WARN} {pkg} не встановлено ({why}); ядро працює і без нього. "
                  f"Встановлення: pip install -r requirements.txt")

    from nl2sql.config import DB_PATH, load_settings
    if not DB_PATH.exists():
        print(f"{WARN} БД не знайдено -- створюю {DB_PATH}")
        import build_db
        build_db.build(quiet=True)
    from nl2sql.db import Database
    db = Database()
    n = db.execute("SELECT COUNT(*) FROM disciplines").rows[0][0]
    print(f"{OK} БД {DB_PATH.name}: таблиць {len(db.tables())}, дисциплін {n}")

    settings = load_settings()
    from nl2sql.llm import OllamaClient
    llm = OllamaClient(settings)
    ok, msg = llm.check()
    print(f"{OK if ok else FAIL} {msg}")
    if not ok:
        problems += 1
        print("        Встановлення Ollama: https://ollama.com/download , далі в терміналі:\n"
              f"        ollama pull {settings.model}")
    cache_n = len(llm.cache) if llm.cache is not None else 0
    print(f"{OK} Кеш відповідей моделі: {cache_n} записів "
          f"(для перегляду результатів без Ollama: python evaluate.py --offline)")

    if args.smoke and ok:
        from nl2sql.agent import SQLAgent
        q = "Скільки кредитів ЄКТС має дисципліна «Методи та системи штучного інтелекту»?"
        print(f"\nТестове запитання агенту: {q}")
        res = SQLAgent(llm, db, max_steps=settings.agent_max_steps).run(q)
        print(f"SQL: {res.sql}\nРезультат: {res.result.rows if res.result and res.result.ok else res.result.error}"
              f"\nВідповідь: {res.answer}\nКроків: {res.steps}, час моделі {res.llm_seconds:.1f} с")

    print("\nГотово до роботи." if problems == 0 else f"\nЗнайдено проблем: {problems}.")
    return problems


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
