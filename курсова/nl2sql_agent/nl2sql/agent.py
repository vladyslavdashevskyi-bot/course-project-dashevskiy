"""ReAct-агент «природна мова -> SQL», написаний з нуля (без фреймворків).

Цикл (за Yao et al., 2023 та заняттям 4.3 курсу):
    Thought -> Action -> Action Input -> [виконання інструмента] -> Observation -> ...
    ... -> Final Answer

Модель генерує текст до стоп-послідовності "Observation:"; програма
розбирає назву інструмента та його вхід, виконує інструмент і повертає
результат моделі наступним повідомленням. Відповіддю агента вважається
результат ОСТАННЬОГО успішно виконаного запиту run_sql.
"""
import re
import time

from .baseline import RunResult
from .db import Database, ExecResult, schema_text
from .llm import OllamaClient
from .prompts import AGENT_SYSTEM, few_shot_block
from .sql_utils import extract_sql
from .tools import Toolbox

ACTION_RE = re.compile(r"Action\s*:\s*([A-Za-z_]+)", re.IGNORECASE)
INPUT_RE = re.compile(r"Action\s*Input\s*:\s*(.*)", re.IGNORECASE | re.DOTALL)
FINAL_RE = re.compile(r"Final\s*Answer\s*:\s*(.*)", re.IGNORECASE | re.DOTALL)

EXAMPLE_ANSWER = "Мороз Тетяна Юріївна"   # перевіряється тестом tests/test_core.py


def build_agent_system(max_steps):
    return AGENT_SYSTEM.format(schema=schema_text(), examples=few_shot_block(),
                               max_steps=max_steps, example_answer=EXAMPLE_ANSWER)


def _clean_thought(t):
    return re.sub(r"^\s*Thought\s*:\s*", "", t.strip(), flags=re.IGNORECASE).strip()


def parse_step(text):
    """Розбір одного кроку моделі -> (thought, action, action_input, final)."""
    final = None
    text = text.replace("**", "").replace("__", "")   # markdown-виділення **Action:**
    m_final = FINAL_RE.search(text)
    m_act = ACTION_RE.search(text)
    # якщо в одному повідомленні є і дія, і фінальна відповідь, пріоритет має
    # те, що стоїть раніше: модель не бачила результату дії, тож «фінальна
    # відповідь» після неї -- галюцинація
    if m_final and (not m_act or m_final.start() < m_act.start()):
        final = m_final.group(1).strip()
        return _clean_thought(text[: m_final.start()]), None, None, final
    if not m_act:
        return _clean_thought(text), None, None, None
    action = m_act.group(1).strip().lower()
    m_in = INPUT_RE.search(text, m_act.end())
    action_input = ""
    m_call = re.match(r"\s*[\(\[](.*)[\)\]]\s*$", text[m_act.end():].split("\n")[0])
    if not m_in and m_call:
        # альтернативний формат: Action: run_sql(SELECT ...) або search_value[майор]
        action_input = m_call.group(1).strip().strip("\"'")
    if m_in:
        action_input = m_in.group(1)
        # відкидаємо все, що модель «нафантазувала» після входу
        action_input = re.split(r"\n\s*(?:Observation|Thought|Action)\s*:", action_input)[0]
        action_input = action_input.strip().strip("`").strip()
        if action_input.lower().startswith("sql"):
            action_input = action_input[3:].strip()
    thought = _clean_thought(text[: m_act.start()])
    return thought, action, action_input, None


class SQLAgent:
    def __init__(self, llm: OllamaClient, db: Database, max_steps=8, max_rows=15,
                 tools=("search_value", "describe_table", "run_sql")):
        self.llm = llm
        self.db = db
        self.max_steps = max_steps
        self.toolbox = Toolbox(db, max_rows=max_rows)
        self.enabled = set(tools)

    def run(self, question, on_step=None):
        t0 = time.time()
        res = RunResult(method="agent", question=question)
        messages = [
            {"role": "system", "content": build_agent_system(self.max_steps)},
            {"role": "user", "content": f"Question: {question}"},
        ]
        last_ok_sql, last_ok_result = "", None
        last_any_sql, last_err = "", ""
        seen_actions = set()

        for step in range(1, self.max_steps + 1):
            resp = self.llm.chat(messages, stop=["Observation:", "\nObservation"])
            res.llm_calls += 1
            res.steps = step
            res.prompt_tokens += resp.prompt_tokens
            res.completion_tokens += resp.completion_tokens
            res.llm_seconds += resp.seconds
            text = resp.text.strip()
            thought, action, action_input, final = parse_step(text)
            entry = {"step": step, "type": "llm", "text": text, "thought": thought,
                     "action": action, "input": action_input, "final": final,
                     "cached": resp.cached}

            if final is not None:
                if last_ok_result is None:
                    # відповідь без жодного виконаного запиту не приймається
                    obs = ("You must execute the SQL query that answers the question "
                           "with run_sql before giving the Final Answer.")
                    entry["observation"] = obs
                    res.trace.append(entry)
                    if on_step:
                        on_step(entry)
                    messages.append({"role": "assistant", "content": text})
                    messages.append({"role": "user", "content": f"Observation: {obs}"})
                    continue
                res.answer = final
                res.trace.append(entry)
                if on_step:
                    on_step(entry)
                break

            if action is None:
                obs = ("Invalid format. Use 'Action: <tool>' and 'Action Input: <input>', "
                       "or finish with 'Final Answer: ...'.")
                # модель могла написати SQL без формату -- спробуємо його виконати
                sql = extract_sql(text)
                if sql:
                    action, action_input = "run_sql", sql
                    entry["action"], entry["input"] = action, action_input
                    entry["note"] = "SQL без формату Action -- виконано як run_sql"
                else:
                    entry["observation"] = obs
                    res.trace.append(entry)
                    if on_step:
                        on_step(entry)
                    messages.append({"role": "assistant", "content": text})
                    messages.append({"role": "user", "content": f"Observation: {obs}"})
                    continue

            key = (action, (action_input or "").strip().lower())
            repeated = key in seen_actions
            seen_actions.add(key)

            if action not in self.enabled:
                obs = (f"Unknown tool '{action}'. Available tools: "
                       f"{', '.join(sorted(self.enabled))}.")
            elif action == "search_value":
                obs = self.toolbox.search_value(action_input or "")
            elif action == "describe_table":
                obs = self.toolbox.describe_table(action_input or "")
            else:  # run_sql
                sql = extract_sql(action_input) or (action_input or "")
                entry["input"] = sql
                last_any_sql = sql
                exec_res, obs = self.toolbox.run_sql(sql)
                if exec_res.ok:
                    last_ok_sql, last_ok_result = sql, exec_res
                else:
                    last_err = exec_res.error
            if repeated:
                obs += ("\nNote: you already performed exactly this action. If the "
                        "result answers the question, give the Final Answer now.")

            entry["observation"] = obs
            res.trace.append(entry)
            if on_step:
                on_step(entry)
            messages.append({"role": "assistant", "content": text})
            messages.append({"role": "user", "content": f"Observation: {obs}"})
        else:
            res.status = "max_steps"

        res.sql = last_ok_sql or last_any_sql
        if last_ok_result is not None:
            res.result = last_ok_result
            if res.status != "max_steps":
                res.status = "ok"
        elif last_any_sql:
            res.result = ExecResult(False, error=last_err or "запит не виконано")
            if res.status != "max_steps":
                res.status = "sql_error"
        else:
            res.result = ExecResult(False, error="агент не виконав жодного запиту")
            if res.status != "max_steps":
                res.status = "no_sql"
        res.seconds = time.time() - t0
        return res
