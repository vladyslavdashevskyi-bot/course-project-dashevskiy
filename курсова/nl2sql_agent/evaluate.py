"""Оцінювання: базова лінія проти ReAct-агента на фіксованих наборах запитань.

Обидва методи запускаються на ТИХ САМИХ запитаннях, з тією самою моделлю,
схемою, прикладами та параметрами генерації (temperature=0, seed=42).
Метрика -- execution accuracy (див. nl2sql/metrics.py).

Приклади:
    python evaluate.py                         # набори A і B, обидва методи
    python evaluate.py --sets test --limit 5   # швидка перевірка на 5 запитаннях
    python evaluate.py --offline               # відтворити цифри з кешу без Ollama
    python evaluate.py --model qwen2.5-coder:3b

Результати пишуться після КОЖНОГО запитання (results/<модель>/*.jsonl),
тож перерваний запуск (Ctrl+C) можна продовжити тією самою командою.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from nl2sql.agent import SQLAgent                       # noqa: E402
from nl2sql.baseline import run_baseline                # noqa: E402
from nl2sql.config import EVAL_DIR, RESULTS_DIR, load_settings  # noqa: E402
from nl2sql.console import setup_console                 # noqa: E402
from nl2sql.db import Database                          # noqa: E402
from nl2sql.llm import CacheMiss, LLMError, OllamaClient  # noqa: E402
from nl2sql.metrics import compare                      # noqa: E402
from nl2sql.report import summarize, summary_markdown   # noqa: E402

SET_FILES = {"test": "test_questions.json", "paraphrase": "paraphrase_questions.json",
             "dev": "dev_questions.json"}


def load_questions(set_name):
    path = EVAL_DIR / SET_FILES[set_name]
    return json.loads(path.read_text(encoding="utf-8"))


def run_one(method, q, llm, db, agent):
    if method == "baseline":
        return run_baseline(q["question"], llm, db)
    return agent.run(q["question"])


def make_record(set_name, method, q, res, gold, cmp_res):
    pred = res.result
    return {
        "id": q["id"], "set": set_name, "method": method,
        "difficulty": q["difficulty"], "type": q["type"],
        "value_linking": q["value_linking"],
        "question": q["question"], "gold_sql": q["gold_sql"],
        "pred_sql": res.sql, "status": res.status,
        "exec_ok": bool(pred is not None and pred.ok),
        "strict": cmp_res["strict"], "relaxed": cmp_res["relaxed"],
        "rows_gold": gold.row_count,
        "rows_pred": pred.row_count if pred is not None and pred.ok else 0,
        "pred_preview": [list(map(str, r)) for r in (pred.rows[:5] if pred and pred.ok else [])],
        "error": "" if pred is None or pred.ok else pred.error,
        "answer": res.answer,
        "llm_calls": res.llm_calls, "steps": res.steps,
        "prompt_tokens": res.prompt_tokens, "completion_tokens": res.completion_tokens,
        "llm_seconds": round(res.llm_seconds, 2), "wall_seconds": round(res.seconds, 2),
        "trace": res.trace,
    }


def main():
    setup_console()
    ap = argparse.ArgumentParser(description="Оцінювання NL->SQL: базова лінія vs агент")
    ap.add_argument("--sets", nargs="+", default=["test", "paraphrase"],
                    choices=list(SET_FILES), help="набори запитань")
    ap.add_argument("--methods", nargs="+", default=["baseline", "agent"],
                    choices=["baseline", "agent"])
    ap.add_argument("--model", help="модель Ollama (типово з config.json)")
    ap.add_argument("--host", help="адреса Ollama, напр. http://localhost:11434")
    ap.add_argument("--limit", type=int, help="лише перші N запитань кожного набору")
    ap.add_argument("--ids", help="лише вказані id через кому, напр. T01,T29")
    ap.add_argument("--offline", action="store_true",
                    help="не звертатися до Ollama, брати відповіді лише з кешу")
    ap.add_argument("--no-cache", action="store_true", help="не використовувати кеш відповідей")
    ap.add_argument("--fresh", action="store_true", help="почати заново (ігнорувати збережені результати)")
    ap.add_argument("--run-name", help="назва папки results/<назва> (типово -- назва моделі)")
    args = ap.parse_args()

    cache_mode = "readonly" if args.offline else ("off" if args.no_cache else None)
    settings = load_settings(model=args.model, ollama_host=args.host)
    llm = OllamaClient(settings, cache_mode=cache_mode)
    if not args.offline:
        ok, msg = llm.check()
        print(msg)
        if not ok:
            sys.exit(1)
    db = Database()
    agent = SQLAgent(llm, db, max_steps=settings.agent_max_steps,
                     max_rows=settings.max_rows_shown)

    run_name = args.run_name or re.sub(r"[^\w.-]+", "_", settings.model)
    out_dir = RESULTS_DIR / run_name
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "settings.json").write_text(
        json.dumps({**settings.as_dict(), "sets": args.sets, "methods": args.methods},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    ids = set(args.ids.split(",")) if args.ids else None
    print(f"Модель: {settings.model} | параметри: {settings.llm_options()} | результати: {out_dir}")
    try:
        for set_name in args.sets:
            questions = load_questions(set_name)
            if ids:
                questions = [q for q in questions if q["id"] in ids]
            if args.limit:
                questions = questions[: args.limit]
            for method in args.methods:   # спершу всі запитання одним методом:
                path = out_dir / f"{set_name}_{method}.jsonl"   # Ollama кешує спільний префікс промпту
                if args.fresh and path.exists():
                    path.unlink()
                done = set()
                if path.exists():
                    for line in path.read_text(encoding="utf-8").splitlines():
                        if line.strip():
                            done.add(json.loads(line)["id"])
                todo = [q for q in questions if q["id"] not in done]
                print(f"\n=== {set_name} / {method}: {len(questions)} запитань, "
                      f"виконано раніше {len(questions) - len(todo)} ===")
                t_start = time.time()
                for k, q in enumerate(todo, 1):
                    gold = db.execute(q["gold_sql"])
                    res = run_one(method, q, llm, db, agent)
                    cmp_res = compare(gold, res.result)
                    rec = make_record(set_name, method, q, res, gold, cmp_res)
                    with path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    elapsed = time.time() - t_start
                    eta = elapsed / k * (len(todo) - k)
                    mark = "✓" if rec["relaxed"] else "✗"
                    print(f"[{method}] {q['id']:<5} {mark}  кроків: {res.steps}  "
                          f"{res.llm_seconds:5.1f} с  статус: {res.status:<9} "
                          f"(залишилось ~{eta / 60:.0f} хв)", flush=True)
    except KeyboardInterrupt:
        print("\nПерервано. Збережені результати не втрачено -- "
              "запустіть ту саму команду ще раз, щоб продовжити.")
    except CacheMiss as exc:
        print(f"\n{exc}")
    except LLMError as exc:
        print(f"\nПомилка LLM: {exc}\nЗбережені результати не втрачено -- "
              "усуньте причину і запустіть ту саму команду ще раз.")

    recs = []
    for path in sorted(out_dir.glob("*.jsonl")):
        recs += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not recs:
        return
    summ = summarize(recs)
    (out_dir / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    md = summary_markdown(summ, title=f"Результати оцінювання — модель {settings.model}")
    (out_dir / "summary.md").write_text(md, encoding="utf-8")
    print("\n" + md)
    try:
        from make_charts import make_all
        files = make_all(out_dir)
        print("Графіки збережено:", ", ".join(Path(f).name for f in files))
    except ImportError:
        print("(matplotlib не встановлено -- графіки пропущено: pip install -r requirements.txt)")


if __name__ == "__main__":
    main()
