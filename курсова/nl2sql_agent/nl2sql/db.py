"""Безпечний доступ до локальної БД SQLite.

Ключові рішення:
* підключення лише для читання (URI-параметр mode=ro): навіть якщо модель
  згенерує DELETE/DROP, SQLite відмовить на рівні рушія;
* додаткова перевірка тексту запиту: дозволено лише один оператор
  SELECT/WITH (захист у глибину);
* обмеження часу виконання через progress handler, щоб «важкий» запит,
  згенерований моделлю, не підвісив програму;
* LIKE, lower() і upper() з підтримкою кирилиці: вбудовані функції SQLite
  нечутливі до регістру лише для латиниці, а дані й запитання українською.
  Ці функції однакові для базової лінії й агента, тож порівняння чесне.
"""
import re
import sqlite3
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .config import DB_PATH, SCHEMA_PATH

APOSTROPHES = str.maketrans({"\u2019": "'", "\u02bc": "'", "`": "'", "\u2018": "'"})
FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|PRAGMA|"
    r"VACUUM|REINDEX|TRUNCATE|GRANT)\b",
    re.IGNORECASE,
)


def norm_text(value):
    """Нормалізація тексту для пошуку: регістр + різні види апострофа."""
    return str(value).translate(APOSTROPHES).casefold()


@lru_cache(maxsize=512)
def _like_regex(pattern, escape):
    pattern = norm_text(pattern)
    out, i = [], 0
    while i < len(pattern):
        ch = pattern[i]
        if escape and ch == escape and i + 1 < len(pattern):
            out.append(re.escape(pattern[i + 1]))
            i += 2
            continue
        if ch == "%":
            out.append(".*")
        elif ch == "_":
            out.append(".")
        else:
            out.append(re.escape(ch))
        i += 1
    return re.compile("^" + "".join(out) + "$", re.DOTALL)


def _unicode_like(pattern, value, escape=None):
    if pattern is None or value is None:
        return None
    return 1 if _like_regex(pattern, escape).match(norm_text(value)) else 0


def _lower(value):
    return value.lower() if isinstance(value, str) else value


def _upper(value):
    return value.upper() if isinstance(value, str) else value


@dataclass
class ExecResult:
    ok: bool
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    error: str = ""
    seconds: float = 0.0

    @property
    def row_count(self):
        return len(self.rows)


def strip_sql_comments(sql):
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    sql = re.sub(r"--[^\n]*", " ", sql)
    return sql


def check_sql(sql):
    """Повертає None, якщо запит допустимий, або текст причини відмови."""
    if not sql or not sql.strip():
        return "порожній запит"
    body = strip_sql_comments(sql).strip().rstrip(";").strip()
    if not body:
        return "порожній запит"
    # більше одного оператора (крапка з комою поза рядковими літералами)
    no_strings = re.sub(r"'(?:[^']|'')*'", "''", body)
    if ";" in no_strings:
        return "дозволено лише один SQL-оператор"
    if not re.match(r"^(SELECT|WITH)\b", body, re.IGNORECASE):
        return "дозволено лише запити SELECT (читання даних)"
    if FORBIDDEN.search(no_strings):
        return "запит містить заборонену команду модифікації даних"
    return None


class Database:
    """Обгортка над SQLite-підключенням лише для читання."""

    def __init__(self, path=DB_PATH, timeout_s=5.0):
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(
                f"Файл БД не знайдено: {self.path}. Створіть його: python build_db.py"
            )
        uri = self.path.resolve().as_uri() + "?mode=ro"
        self.con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        self.con.create_function("like", 2, _unicode_like, deterministic=True)
        self.con.create_function("like", 3, _unicode_like, deterministic=True)
        self.con.create_function("lower", 1, _lower, deterministic=True)
        self.con.create_function("upper", 1, _upper, deterministic=True)
        self.timeout_s = timeout_s
        self._deadline = None
        self.con.set_progress_handler(self._progress, 10_000)

    def _progress(self):
        if self._deadline is not None and time.monotonic() > self._deadline:
            return 1  # ненульове значення перериває запит
        return 0

    def execute(self, sql, max_rows=None):
        """Виконує запит і ніколи не кидає виняток: помилка -> ExecResult(ok=False)."""
        t0 = time.monotonic()
        problem = check_sql(sql)
        if problem:
            return ExecResult(False, error=problem, seconds=0.0)
        body = strip_sql_comments(sql).strip().rstrip(";")
        self._deadline = time.monotonic() + self.timeout_s
        try:
            cur = self.con.execute(body)
            columns = [d[0] for d in (cur.description or [])]
            rows = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
            return ExecResult(True, columns, [tuple(r) for r in rows],
                              seconds=time.monotonic() - t0)
        except sqlite3.OperationalError as exc:
            msg = str(exc)
            if "interrupted" in msg:
                msg = f"запит перевищив ліміт часу {self.timeout_s} с"
            return ExecResult(False, error=msg, seconds=time.monotonic() - t0)
        except Exception as exc:  # noqa: BLE001 - показуємо будь-яку помилку SQLite
            return ExecResult(False, error=f"{type(exc).__name__}: {exc}",
                              seconds=time.monotonic() - t0)
        finally:
            self._deadline = None

    # ---- метадані -----------------------------------------------------------
    def tables(self):
        cur = self.con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        return [r[0] for r in cur.fetchall()]

    def columns(self, table):
        return [(r[1], r[2]) for r in self.con.execute(f'PRAGMA table_info("{table}")')]

    def text_columns(self):
        out = []
        for t in self.tables():
            for name, ctype in self.columns(t):
                if "TEXT" in (ctype or "").upper():
                    out.append((t, name))
        return out

    def close(self):
        self.con.close()


def schema_text():
    """Текст схеми для промпту: CREATE TABLE з коментарями, без шапки файлу."""
    lines = SCHEMA_PATH.read_text(encoding="utf-8").splitlines()
    while lines and (lines[0].startswith("--") or not lines[0].strip()):
        lines.pop(0)
    return "\n".join(lines).strip()


def format_table(columns, rows, max_rows=15, max_width=60):
    """Текстова таблиця для консолі та для спостережень агента."""
    if not columns:
        return "(запит не повернув стовпців)"
    shown = rows[:max_rows]

    def cell(v):
        s = "NULL" if v is None else (f"{v:g}" if isinstance(v, float) else str(v))
        return s if len(s) <= max_width else s[: max_width - 1] + "…"

    table = [[cell(c) for c in columns]] + [[cell(v) for v in r] for r in shown]
    widths = [max(len(row[i]) for row in table) for i in range(len(columns))]
    fmt = lambda r: " | ".join(v.ljust(w) for v, w in zip(r, widths))  # noqa: E731
    lines = [fmt(table[0]), "-+-".join("-" * w for w in widths)]
    lines += [fmt(r) for r in table[1:]]
    if len(rows) > max_rows:
        lines.append(f"... ще {len(rows) - max_rows} рядк(ів)")
    return "\n".join(lines)
