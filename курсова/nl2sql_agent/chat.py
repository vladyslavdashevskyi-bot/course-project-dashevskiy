"""Інтерактивний режим: запитання українською -> SQL -> відповідь із БД.

Запуск:
    python chat.py                 # агент (типово), з показом ходу міркувань
    python chat.py --method baseline
    python chat.py --quiet         # без трасування кроків агента
    python chat.py -q "Хто читає лекції з машинного навчання для групи 243?"

Команди під час роботи:  :agent  :baseline  :trace  :schema  :examples  :help  :exit
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from nl2sql.agent import SQLAgent                     # noqa: E402
from nl2sql.baseline import run_baseline              # noqa: E402
from nl2sql.config import load_settings               # noqa: E402
from nl2sql.console import setup_console, color       # noqa: E402
from nl2sql.db import Database, format_table, schema_text  # noqa: E402
from nl2sql.llm import CacheMiss, LLMError, OllamaClient   # noqa: E402

EXAMPLES = [
    "Скільки кредитів має дисципліна «Методи та системи штучного інтелекту»?",
    "Хто читає лекції з методів та систем штучного інтелекту для групи 243?",
    "Які дисципліни є передумовами для машинного навчання?",
    "Скільки майорів працює на кафедрі № 22?",
    "Які кафедри не забезпечують жодної вибіркової дисципліни?",
    "Яка середня кількість курсантів у групах кожної спеціальності?",
]

HELP = """Команди:
  :agent      -- відповідає ReAct-агент з інструментами (типово)
  :baseline   -- відповідає базова лінія (один виклик моделі)
  :trace      -- увімкнути/вимкнути показ кроків агента
  :schema     -- показати схему БД
  :examples   -- приклади запитань
  :exit       -- вихід (також Ctrl+C)"""


def print_step(entry):
    step = entry["step"]
    if entry.get("thought"):
        print(color(f"  [{step}] Thought: {entry['thought']}", "grey"))
    if entry.get("action"):
        print(color(f"  [{step}] Action: {entry['action']}", "cyan"))
        print(color(f"       Input: {entry.get('input', '')}", "cyan"))
    if entry.get("final") is not None:
        print(color(f"  [{step}] Final Answer: {entry['final']}", "green"))
    if entry.get("observation"):
        obs = entry["observation"]
        obs = "\n".join("       " + line for line in obs.splitlines()[:12])
        print(color(f"       Observation:\n{obs}", "yellow"))


def answer(question, method, llm, db, agent, trace):
    if method == "baseline":
        res = run_baseline(question, llm, db)
    else:
        res = agent.run(question, on_step=print_step if trace else None)
    print()
    print(color("SQL:", "bold"), res.sql or "(не згенеровано)")
    if res.result is not None and res.result.ok:
        print(format_table(res.result.columns, res.result.rows, max_rows=20))
        print(f"(рядків: {res.result.row_count})")
    else:
        err = res.result.error if res.result is not None else "немає результату"
        print(color(f"Помилка: {err}", "red"))
    if res.answer:
        print(color("Відповідь: ", "bold") + res.answer)
    print(color(f"[{method}: викликів моделі {res.llm_calls}, {res.llm_seconds:.1f} с]", "grey"))


def main():
    setup_console()
    ap = argparse.ArgumentParser(description="NL->SQL чат над каталогом дисциплін")
    ap.add_argument("--method", choices=["agent", "baseline"], default="agent")
    ap.add_argument("--model", help="модель Ollama (типово з config.json)")
    ap.add_argument("--host", help="адреса Ollama")
    ap.add_argument("--quiet", action="store_true", help="не показувати кроки агента")
    ap.add_argument("--offline", action="store_true",
                    help="лише відповіді з кешу (для демонстрації без Ollama)")
    ap.add_argument("-q", "--question", help="поставити одне запитання і вийти")
    args = ap.parse_args()

    settings = load_settings(model=args.model, ollama_host=args.host)
    llm = OllamaClient(settings, cache_mode="readonly" if args.offline else None)
    if not args.offline:
        ok, msg = llm.check()
        print(color(msg, "green" if ok else "red"))
        if not ok:
            sys.exit(1)
    else:
        print(color("Режим offline: використовуються лише збережені відповіді моделі "
                    "(запитання з eval/*.json).", "yellow"))
    db = Database()
    agent = SQLAgent(llm, db, max_steps=settings.agent_max_steps,
                     max_rows=settings.max_rows_shown)
    method, trace = args.method, not args.quiet

    if args.question:
        answer(args.question, method, llm, db, agent, trace)
        return

    print(color("\nNL->SQL агент над БД «Каталог дисциплін». Запитання -- українською.", "bold"))
    print("Наприклад: " + EXAMPLES[1])
    print("Довідка: :help\n")
    while True:
        try:
            q = input(color(f"[{method}] > ", "bold")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not q:
            continue
        if q in (":exit", ":quit", ":q", "exit", "вихід"):
            break
        if q == ":help":
            print(HELP)
        elif q in (":agent", ":baseline"):
            method = q[1:]
            print(f"Метод: {method}")
        elif q == ":trace":
            trace = not trace
            print(f"Показ кроків: {'увімкнено' if trace else 'вимкнено'}")
        elif q == ":schema":
            print(schema_text())
        elif q == ":examples":
            print("\n".join(f"  - {e}" for e in EXAMPLES))
        else:
            try:
                answer(q, method, llm, db, agent, trace)
            except CacheMiss:
                print(color("У режимі offline відповіді на це запитання немає в кеші.", "red"))
            except LLMError as exc:
                print(color(f"Помилка LLM: {exc}", "red"))
            print()


if __name__ == "__main__":
    main()
