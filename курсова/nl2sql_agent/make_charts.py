"""Графіки за результатами оцінювання (PNG для звіту та презентації).

Запуск: python make_charts.py [results/<назва_прогону>]
"""
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from nl2sql.report import load_records, summarize, failure_kind  # noqa: E402

# Перевірена категоріальна палітра (слоти 1-2): синій і помаранчевий,
# достатньо розрізнювані й для людей з порушеннями кольоросприйняття.
COLORS = {"baseline": "#f47230", "agent": "#257de0"}
LABELS = {"baseline": "Базова лінія (1 виклик LLM)", "agent": "ReAct-агент з інструментами"}
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11,
    "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT, "text.color": TEXT,
    "xtick.color": TEXT2, "ytick.color": TEXT2,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.axisbelow": True, "figure.dpi": 100, "savefig.dpi": 200,
    "legend.frameon": False,
})


def _bars(ax, groups, values_by_method, fmt="{:.0f}%", ylim=None):
    methods = [m for m in ("baseline", "agent") if m in values_by_method]
    n = len(methods)
    width = 0.36
    for i, m in enumerate(methods):
        xs = [g + (i - (n - 1) / 2) * (width + 0.02) for g in range(len(groups))]
        vals = values_by_method[m]
        bars = ax.bar(xs, vals, width=width, color=COLORS[m], label=LABELS[m],
                      edgecolor="white", linewidth=1.5)
        for b, v in zip(bars, vals):
            ax.annotate(fmt.format(v), (b.get_x() + b.get_width() / 2, b.get_height()),
                        xytext=(0, 3), textcoords="offset points",
                        ha="center", va="bottom", fontsize=10, color=TEXT)
    ax.set_xticks(range(len(groups)))
    ax.set_xticklabels(groups)
    if ylim:
        ax.set_ylim(*ylim)
    ax.legend(loc="upper left", ncol=2, bbox_to_anchor=(0, 1.13))


def make_all(run_dir):
    run_dir = Path(run_dir)
    recs = load_records(run_dir)
    if not recs:
        print(f"У {run_dir} немає результатів")
        return []
    summ = summarize(recs)["by_run"]
    files = []

    # 1. Загальна точність на наборах A і B
    sets = [s for s in ("test", "paraphrase") if any(k.startswith(s + "/") for k in summ)]
    set_titles = {"test": "Набір A\n(40 запитань)", "paraphrase": "Набір B\n(20 перефразувань)"}
    vals = {m: [100 * summ[f"{s}/{m}"]["ex_rate"] if f"{s}/{m}" in summ else 0 for s in sets]
            for m in ("baseline", "agent") if any(f"{s}/{m}" in summ for s in sets)}
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    _bars(ax, [set_titles[s] for s in sets], vals, ylim=(0, 105))
    ax.set_ylabel("Execution accuracy, %")
    fig.tight_layout()
    files.append(run_dir / "fig_ex_overall.png")
    fig.savefig(files[-1])
    plt.close(fig)

    # 2. Точність за складністю (набір A)
    if any(k.startswith("test/") for k in summ):
        diffs = [("easy", "прості\n(12)"), ("medium", "середні\n(16)"), ("hard", "складні\n(12)")]
        vals = {}
        for m in ("baseline", "agent"):
            s = summ.get(f"test/{m}")
            if s:
                vals[m] = [100 * s["by_difficulty"][d]["ex"] / s["by_difficulty"][d]["n"]
                           if d in s["by_difficulty"] else 0 for d, _ in diffs]
        fig, ax = plt.subplots(figsize=(7.5, 4.6))
        _bars(ax, [t for _, t in diffs], vals, ylim=(0, 105))
        ax.set_ylabel("Execution accuracy, %")
        fig.tight_layout()
        files.append(run_dir / "fig_ex_by_difficulty.png")
        fig.savefig(files[-1])
        plt.close(fig)

        # 3. Зіставлення значень (value linking)
        vals = {}
        for m in ("baseline", "agent"):
            s = summ.get(f"test/{m}")
            if s:
                vals[m] = [100 * s["by_value_linking"][f]["ex"] / s["by_value_linking"][f]["n"]
                           for f in ("True", "False")]
        n_true = summ.get("test/agent", summ.get("test/baseline"))["by_value_linking"]["True"]["n"]
        n_false = summ.get("test/agent", summ.get("test/baseline"))["by_value_linking"]["False"]["n"]
        fig, ax = plt.subplots(figsize=(7.5, 4.6))
        _bars(ax, [f"потрібне зіставлення\nзначень ({n_true})", f"без зіставлення\nзначень ({n_false})"],
              vals, ylim=(0, 105))
        ax.set_ylabel("Execution accuracy, %")
        fig.tight_layout()
        files.append(run_dir / "fig_ex_value_linking.png")
        fig.savefig(files[-1])
        plt.close(fig)

    # 4. Вартість: час і кількість викликів моделі (два окремі графіки, без подвійної осі).
    # Для часу -- медіана: одиничний збій (напр., сон ПК під час запиту) не спотворює її.
    if any(k.startswith("test/") for k in summ):
        methods = [m for m in ("baseline", "agent") if f"test/{m}" in summ]
        fig, axes = plt.subplots(1, 2, figsize=(9, 4.2))
        for ax, key, title, fmt in (
            (axes[0], "median_latency_s", "Медіанний час на запитання, с", "{:.1f}"),
            (axes[1], "mean_llm_calls", "Середня кількість викликів LLM", "{:.2f}"),
        ):
            vals = [summ[f"test/{m}"][key] for m in methods]
            bars = ax.bar(range(len(methods)), vals, color=[COLORS[m] for m in methods],
                          width=0.55, edgecolor="white", linewidth=1.5)
            for b, v in zip(bars, vals):
                ax.annotate(fmt.format(v), (b.get_x() + b.get_width() / 2, b.get_height()),
                            xytext=(0, 3), textcoords="offset points", ha="center", fontsize=10)
            ax.set_xticks(range(len(methods)))
            ax.set_xticklabels(["Базова лінія", "Агент"][: len(methods)] if methods == ["baseline", "agent"]
                               else [LABELS[m] for m in methods])
            ax.set_title(title, fontsize=11, color=TEXT)
            top = max(vals) if vals else 0
            ax.set_ylim(0, top * 1.2 if top > 0 else 1)
        fig.tight_layout()
        files.append(run_dir / "fig_cost.png")
        fig.savefig(files[-1])
        plt.close(fig)

    # 5. Типи помилок (набір A), горизонтальні стовпці
    test_recs = [r for r in recs if r["set"] == "test"]
    if test_recs:
        kinds = ["SQL з помилкою виконання", "порожній результат", "інша кількість рядків",
                 "ті самі к-сть рядків, інші значення", "немає SQL у відповіді"]
        counts = {m: Counter(failure_kind(r) for r in test_recs if r["method"] == m)
                  for m in ("baseline", "agent")}
        kinds = [k for k in kinds if any(counts[m][k] for m in counts)]
        if kinds:
            fig, ax = plt.subplots(figsize=(8.5, 0.7 * len(kinds) + 1.6))
            h = 0.36
            for i, m in enumerate(("baseline", "agent")):
                ys = [k + (i - 0.5) * (h + 0.02) for k in range(len(kinds))]
                vals = [counts[m][k] for k in kinds]
                bars = ax.barh(ys, vals, height=h, color=COLORS[m], label=LABELS[m],
                               edgecolor="white", linewidth=1.5)
                for b, v in zip(bars, vals):
                    ax.annotate(str(v), (b.get_width(), b.get_y() + b.get_height() / 2),
                                xytext=(3, 0), textcoords="offset points", va="center", fontsize=10)
            ax.set_yticks(range(len(kinds)))
            ax.set_yticklabels(kinds)
            ax.invert_yaxis()
            ax.grid(axis="y", visible=False)
            ax.grid(axis="x", visible=True)
            ax.set_xlabel("Кількість запитань набору A")
            ax.legend(loc="lower right")
            fig.tight_layout()
            files.append(run_dir / "fig_failures.png")
            fig.savefig(files[-1])
            plt.close(fig)

    # 6. Розподіл кількості кроків агента
    agent_recs = [r for r in test_recs if r["method"] == "agent"]
    if agent_recs:
        steps = Counter(r["steps"] for r in agent_recs)
        xs = list(range(1, max(steps) + 1))
        fig, ax = plt.subplots(figsize=(7.5, 4.2))
        bars = ax.bar(xs, [steps.get(x, 0) for x in xs], color=COLORS["agent"], width=0.7,
                      edgecolor="white", linewidth=1.5)
        for b in bars:
            if b.get_height():
                ax.annotate(str(int(b.get_height())), (b.get_x() + b.get_width() / 2, b.get_height()),
                            xytext=(0, 3), textcoords="offset points", ha="center", fontsize=10)
        ax.set_xticks(xs)
        ax.set_xlabel("Кількість кроків циклу ReAct (викликів LLM)")
        ax.set_ylabel("Кількість запитань")
        fig.tight_layout()
        files.append(run_dir / "fig_agent_steps.png")
        fig.savefig(files[-1])
        plt.close(fig)
    return files


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if target is None:
        runs = sorted((ROOT / "results").glob("*/summary.json"))
        if not runs:
            sys.exit("Немає результатів. Спершу запустіть: python evaluate.py")
        target = runs[-1].parent
    out = make_all(target)
    print("Збережено:", *[str(p) for p in out], sep="\n  ")
