"""Базова лінія: один прямий виклик LLM без інструментів і без циклу.

Модель отримує схему БД, три приклади та запитання і має одразу видати
SQL. Запит виконується один раз; помилку чи порожній результат модель не
бачить і виправити не може. Саме це і є «найдешевший спосіб, що
правдоподібно міг би розв'язати ту саму задачу» (заняття 5.1).
"""
import time
from dataclasses import dataclass, field

from .db import Database, ExecResult, schema_text
from .llm import OllamaClient
from .prompts import BASELINE_SYSTEM, few_shot_block
from .sql_utils import extract_sql


@dataclass
class RunResult:
    method: str
    question: str
    sql: str = ""
    result: ExecResult = None
    answer: str = ""
    status: str = "ok"            # ok | no_sql | sql_error | max_steps | llm_error
    llm_calls: int = 0
    steps: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    llm_seconds: float = 0.0
    trace: list = field(default_factory=list)


def build_baseline_messages(question):
    system = BASELINE_SYSTEM.format(schema=schema_text(), examples=few_shot_block())
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Question: {question}\nSQL:"},
    ]


def run_baseline(question, llm: OllamaClient, db: Database):
    t0 = time.time()
    res = RunResult(method="baseline", question=question)
    resp = llm.chat(build_baseline_messages(question))
    res.llm_calls = res.steps = 1
    res.prompt_tokens, res.completion_tokens = resp.prompt_tokens, resp.completion_tokens
    res.llm_seconds = resp.seconds
    res.trace.append({"type": "llm", "text": resp.text, "cached": resp.cached})
    res.sql = extract_sql(resp.text)
    if not res.sql:
        res.status = "no_sql"
        res.result = ExecResult(False, error="у відповіді моделі немає SQL")
    else:
        res.result = db.execute(res.sql)
        res.status = "ok" if res.result.ok else "sql_error"
    res.seconds = time.time() - t0
    return res
