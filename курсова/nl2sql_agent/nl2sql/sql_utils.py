"""Вилучення SQL-запиту з тексту відповіді мовної моделі."""
import re

FENCE_RE = re.compile(r"```(?:sql|sqlite)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
START_RE = re.compile(r"\b(SELECT|WITH)\b", re.IGNORECASE)


def extract_sql(text):
    """Повертає перший SQL-запит із відповіді або порожній рядок.

    Порядок: блок ```sql ...``` -> рядок після 'SQL:' -> перший фрагмент,
    що починається з SELECT/WITH, до крапки з комою або кінця тексту.
    """
    if not text:
        return ""
    for block in FENCE_RE.findall(text):
        block = block.strip()
        if START_RE.match(block):
            return _cut(block)
    m = re.search(r"SQL\s*:\s*(.+)", text, re.DOTALL | re.IGNORECASE)
    if m and START_RE.search(m.group(1)):
        return _cut(m.group(1)[START_RE.search(m.group(1)).start():])
    m = START_RE.search(text)
    if m:
        return _cut(text[m.start():])
    return ""


def _cut(sql):
    # до першої крапки з комою поза рядковими літералами
    out, in_str = [], False
    for ch in sql:
        if ch == "'":
            in_str = not in_str
        if ch == ";" and not in_str:
            break
        out.append(ch)
    sql = "".join(out)
    # відкидаємо можливий пояснювальний текст після запиту (порожній рядок)
    sql = re.split(r"\n\s*\n", sql.strip())[0]
    sql = sql.replace("```", "").strip()
    return sql
