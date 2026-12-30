"""Інструменти агента: search_value, describe_table, run_sql.

Кожен інструмент повертає короткий текст -- «спостереження» (Observation),
яке додається до контексту моделі на наступному кроці циклу ReAct.
"""
import re

from .db import Database, format_table, norm_text

WORD_RE = re.compile(r"[\w'’ʼ-]+", re.UNICODE)


def _word_variants(word):
    """Слово та його «основи»: відкидаємо 1-3 кінцеві літери (мін. 4 літери).

    Українська мова флективна: «майорів», «криптології», «кафедри» у БД
    зберігаються як 'майор', 'Криптологія', 'Кафедра ...'. Найпростіша
    стемізація без словників -- поступово відкидати закінчення.
    """
    out = [(word, 1.0)]
    for cut in (1, 2, 3):
        stem = word[:-cut]
        if len(stem) >= 4:
            out.append((stem, 0.8))
    return out


class Toolbox:
    def __init__(self, db: Database, max_rows=15):
        self.db = db
        self.max_rows = max_rows
        self._text_values = None

    # ---- search_value ------------------------------------------------------
    def _load_values(self):
        values = []
        for table, column in self.db.text_columns():
            res = self.db.execute(f'SELECT DISTINCT "{column}" FROM "{table}" '
                                  f'WHERE "{column}" IS NOT NULL')
            for (v,) in res.rows:
                values.append((table, column, v, norm_text(v)))
        self._text_values = values

    def search_value(self, text, limit=8):
        """Шукає значення в усіх текстових стовпцях БД.

        Оцінка збігу = сума за словами запиту (повне слово 1.0, основа 0.8)
        + бонус 2.0, якщо вся фраза міститься у значенні. Повертає
        найкращі збіги у форматі table.column = 'значення'.
        """
        if self._text_values is None:
            self._load_values()
        phrase = norm_text(text).strip().strip("\"'«»„“”")
        words = [w for w in WORD_RE.findall(phrase) if len(w) >= 2]
        if not words:
            return "Порожній запит для пошуку."
        variants = [_word_variants(w) for w in words]
        scored = []
        for table, column, value, nv in self._text_values:
            score = 2.0 if phrase in nv else 0.0
            for var in variants:
                score += max((wgt for v, wgt in var if v in nv), default=0.0)
            if score > 0:
                scored.append((-score, len(nv), table, column, value))
        if not scored:
            return f"Значення, схожих на '{text}', у текстових стовпцях БД не знайдено."
        scored.sort()
        lines = [f"{t}.{c} = '{v}'" for _, _, t, c, v in scored[:limit]]
        if len(scored) > limit:
            lines.append(f"... та ще {len(scored) - limit} збіг(ів)")
        return "\n".join(lines)

    # ---- describe_table ----------------------------------------------------
    def describe_table(self, name):
        name = name.strip().strip("\"'`[]() ").split()[0] if name.strip() else ""
        tables = self.db.tables()
        if name not in tables:
            return f"Таблиці '{name}' немає. Наявні таблиці: {', '.join(tables)}"
        cols = self.db.columns(name)
        sample = self.db.execute(f'SELECT * FROM "{name}" LIMIT 3')
        header = ", ".join(f"{c} {t}" for c, t in cols)
        return f"Стовпці: {header}\nПриклади рядків:\n" + format_table(
            sample.columns, sample.rows, max_rows=3)

    # ---- run_sql -------------------------------------------------------------
    def run_sql(self, sql):
        res = self.db.execute(sql)
        if not res.ok:
            return res, f"ПОМИЛКА: {res.error}"
        text = format_table(res.columns, res.rows, max_rows=self.max_rows)
        text += f"\n(рядків: {res.row_count})"
        if res.row_count == 0:
            text += ("\nЗапит не повернув жодного рядка. Якщо результат очікувався, "
                     "перевірте значення в умові WHERE за допомогою search_value.")
        return res, text

    NAMES = ("search_value", "describe_table", "run_sql")
