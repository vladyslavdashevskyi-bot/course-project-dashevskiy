"""Підсумкові метрики за результатами оцінювання (без зовнішніх бібліотек)."""
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

METHOD_NAMES = {"baseline": "Базова лінія (1 виклик LLM)", "agent": "ReAct-агент з інструментами"}
SET_NAMES = {"test": "Набір A (40 запитань)", "paraphrase": "Набір B (20 перефразувань)",
             "dev": "Dev-набір (10 запитань)"}
DIFF_NAMES = {"easy": "прості", "medium": "середні", "hard": "складні"}


def load_records(run_dir):
    run_dir = Path(run_dir)
    recs = []
    for path in sorted(run_dir.glob("*.jsonl")):
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    recs.append(json.loads(line))
    return recs


def wilson(k, n, z=1.96):
    """95% довірчий інтервал Вілсона для частки k/n."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def mcnemar_exact(b, c):
    """Точний (біноміальний) тест Мак-Немара для парних бінарних результатів."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def failure_kind(r):
    if r["relaxed"]:
        return "правильно"
    if r["status"] == "llm_error":
        return "помилка звернення до LLM"
    if r["status"] == "no_sql" or not r.get("pred_sql"):
        return "немає SQL у відповіді"
    if not r["exec_ok"]:
        return "SQL з помилкою виконання"
    if r["rows_pred"] == 0:
        return "порожній результат"
    if r["rows_pred"] != r["rows_gold"]:
        return "інша кількість рядків"
    return "ті самі к-сть рядків, інші значення"


def summarize(recs):
    groups = defaultdict(list)
    for r in recs:
        groups[(r["set"], r["method"])].append(r)
    summary = {}
    set_order = {"test": 0, "paraphrase": 1, "dev": 2}
    method_order = {"baseline": 0, "agent": 1}
    ordered = sorted(groups.items(), key=lambda kv: (set_order.get(kv[0][0], 9),
                                                     method_order.get(kv[0][1], 9)))
    for (set_name, method), rows in ordered:
        n = len(rows)
        ex = sum(r["relaxed"] for r in rows)
        strict = sum(r["strict"] for r in rows)
        valid = sum(r["exec_ok"] for r in rows)
        lat = sorted(r["llm_seconds"] for r in rows)
        by_diff = {}
        for d in ("easy", "medium", "hard"):
            sub = [r for r in rows if r["difficulty"] == d]
            if sub:
                by_diff[d] = {"n": len(sub), "ex": sum(r["relaxed"] for r in sub)}
        by_vl = {}
        for flag in (True, False):
            sub = [r for r in rows if r["value_linking"] == flag]
            if sub:
                by_vl[str(flag)] = {"n": len(sub), "ex": sum(r["relaxed"] for r in sub)}
        tool_use = Counter()
        recovered = 0
        for r in rows:
            for step in r.get("trace", []):
                if step.get("action"):
                    tool_use[step["action"]] += 1
            errors = [s for s in r.get("trace", [])
                      if s.get("action") == "run_sql" and str(s.get("observation", "")).startswith("ПОМИЛКА")]
            if errors and r["exec_ok"]:
                recovered += 1
        summary[f"{set_name}/{method}"] = {
            "set": set_name, "method": method, "n": n,
            "ex": ex, "ex_rate": ex / n, "ex_ci95": wilson(ex, n),
            "strict": strict, "strict_rate": strict / n,
            "valid_sql": valid, "valid_rate": valid / n,
            "mean_llm_calls": sum(r["llm_calls"] for r in rows) / n,
            "mean_latency_s": sum(lat) / n,
            "median_latency_s": lat[n // 2] if n % 2 else (lat[n // 2 - 1] + lat[n // 2]) / 2,
            "mean_prompt_tokens": sum(r["prompt_tokens"] for r in rows) / n,
            "mean_completion_tokens": sum(r["completion_tokens"] for r in rows) / n,
            "by_difficulty": by_diff,
            "by_value_linking": by_vl,
            "status": dict(Counter(r["status"] for r in rows)),
            "failures": dict(Counter(failure_kind(r) for r in rows)),
            "tool_use": dict(tool_use),
            "recovered_after_sql_error": recovered,
        }
    # парне порівняння методів на кожному наборі
    paired = {}
    sets = {r["set"] for r in recs}
    for s in sorted(sets, key=lambda x: set_order.get(x, 9)):
        base = {r["id"]: r for r in recs if r["set"] == s and r["method"] == "baseline"}
        agent = {r["id"]: r for r in recs if r["set"] == s and r["method"] == "agent"}
        common = sorted(set(base) & set(agent))
        if not common:
            continue
        b = [i for i in common if base[i]["relaxed"] and not agent[i]["relaxed"]]
        c = [i for i in common if agent[i]["relaxed"] and not base[i]["relaxed"]]
        paired[s] = {
            "n": len(common),
            "both_correct": sum(base[i]["relaxed"] and agent[i]["relaxed"] for i in common),
            "both_wrong": sum(not base[i]["relaxed"] and not agent[i]["relaxed"] for i in common),
            "only_baseline": b, "only_agent": c,
            "mcnemar_p": mcnemar_exact(len(b), len(c)),
        }
    return {"by_run": summary, "paired": paired}


def pct(x):
    return f"{100 * x:.1f}%"


def summary_markdown(summ, title="Результати оцінювання"):
    lines = [f"# {title}", ""]
    lines.append("| Набір | Метод | N | EX (основна) | 95% ДІ | EX strict | Валідний SQL | "
                 "Викликів LLM | Час, с (сер.) | Час, с (медіана) |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for key, s in summ["by_run"].items():
        lo, hi = s["ex_ci95"]
        lines.append(
            f"| {SET_NAMES.get(s['set'], s['set'])} | {METHOD_NAMES.get(s['method'], s['method'])} "
            f"| {s['n']} | {s['ex']}/{s['n']} ({pct(s['ex_rate'])}) | {pct(lo)}–{pct(hi)} "
            f"| {pct(s['strict_rate'])} | {pct(s['valid_rate'])} | {s['mean_llm_calls']:.2f} "
            f"| {s['mean_latency_s']:.1f} | {s['median_latency_s']:.1f} |")
    lines += ["", "## Точність за складністю запитань", "",
              "| Набір | Метод | прості | середні | складні | потрібне зіставлення значень | без зіставлення |",
              "|---|---|---|---|---|---|---|"]
    for key, s in summ["by_run"].items():
        cells = []
        for d in ("easy", "medium", "hard"):
            v = s["by_difficulty"].get(d)
            cells.append(f"{v['ex']}/{v['n']}" if v else "—")
        for flag in ("True", "False"):
            v = s["by_value_linking"].get(flag)
            cells.append(f"{v['ex']}/{v['n']}" if v else "—")
        lines.append(f"| {s['set']} | {s['method']} | " + " | ".join(cells) + " |")
    lines += ["", "## Типи помилок", ""]
    for key, s in summ["by_run"].items():
        fails = ", ".join(f"{k}: {v}" for k, v in sorted(s["failures"].items()))
        lines.append(f"- **{key}** — {fails}")
        if s["method"] == "agent":
            tools = ", ".join(f"{k}: {v}" for k, v in sorted(s["tool_use"].items()))
            lines.append(f"  - виклики інструментів: {tools}; "
                         f"виправлено після помилки SQL: {s['recovered_after_sql_error']}")
    if summ["paired"]:
        lines += ["", "## Парне порівняння (ті самі запитання)", ""]
        for s, p in summ["paired"].items():
            lines.append(
                f"- **{s}**: обидва правильно {p['both_correct']}, обидва хибно {p['both_wrong']}, "
                f"лише базова лінія {len(p['only_baseline'])} {p['only_baseline']}, "
                f"лише агент {len(p['only_agent'])} {p['only_agent']}; "
                f"точний тест Мак-Немара p = {p['mcnemar_p']:.4f}")
    return "\n".join(lines) + "\n"
