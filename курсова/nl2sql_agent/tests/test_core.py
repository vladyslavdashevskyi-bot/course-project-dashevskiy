"""Модульні тести ядра (без мовної моделі): python -m unittest discover tests

Перевіряють безпеку виконання SQL, пошук значень, вилучення SQL з тексту,
метрики та роботу циклу агента на заздалегідь заданих (сценарних)
відповідях «моделі». Сценарні відповіді потрібні лише для перевірки
логіки програми -- у звітні результати вони не входять.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nl2sql.agent import EXAMPLE_ANSWER, SQLAgent, parse_step  # noqa: E402
from nl2sql.baseline import run_baseline                       # noqa: E402
from nl2sql.db import Database, check_sql                      # noqa: E402
from nl2sql.llm import LLMResponse                             # noqa: E402
from nl2sql.metrics import relaxed_match, strict_match         # noqa: E402
from nl2sql.sql_utils import extract_sql                       # noqa: E402
from nl2sql.tools import Toolbox                               # noqa: E402


class ScriptedLLM:
    """Замінник LLM: повертає наперед задані відповіді по черзі."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    def chat(self, messages, stop=None, max_tokens=None):
        self.seen.append(messages)
        return LLMResponse(self.replies.pop(0), 10, 5, 0.01)


class TestDatabase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = Database()

    def test_read_only(self):
        self.assertFalse(self.db.execute("DELETE FROM teachers").ok)
        self.assertFalse(self.db.execute("SELECT 1; DROP TABLE teachers").ok)
        self.assertFalse(self.db.execute("PRAGMA writable_schema=1").ok)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM teachers").rows, [(30,)])

    def test_semicolon_inside_string_allowed(self):
        self.assertIsNone(check_sql("SELECT name FROM disciplines WHERE name = 'a;b';"))

    def test_unicode_like_and_apostrophes(self):
        r = self.db.execute("SELECT number FROM departments WHERE name LIKE '%КОМП’ЮТЕРНИХ НАУК%'")
        self.assertEqual(r.rows, [(22,)])
        r = self.db.execute("SELECT upper('майор')")
        self.assertEqual(r.rows, [("МАЙОР",)])

    def test_bad_sql_returns_error_not_exception(self):
        r = self.db.execute("SELECT nope FROM teachers")
        self.assertFalse(r.ok)
        self.assertIn("no such column", r.error)

    def test_example_answer_in_prompt_is_true(self):
        r = self.db.execute(
            "SELECT t.full_name FROM teaching_assignments ta JOIN teachers t ON t.teacher_id = ta.teacher_id "
            "JOIN disciplines d ON d.discipline_id = ta.discipline_id JOIN study_groups g ON g.group_id = ta.group_id "
            "WHERE d.name = 'Криптологія' AND g.number = '242' AND ta.role = 'лектор'")
        self.assertEqual(r.rows, [(EXAMPLE_ANSWER,)])


class TestTools(unittest.TestCase):
    def test_search_value_morphology(self):
        tb = Toolbox(Database())
        self.assertIn("'майор'", tb.search_value("майорів").splitlines()[0])
        self.assertIn("'Криптологія'", tb.search_value("криптології").splitlines()[0])
        self.assertIn("Кафедра комп'ютерних наук", tb.search_value("кафедри комп'ютерних наук").splitlines()[0])
        self.assertIn("не знайдено", tb.search_value("квантова механіка"))


class TestExtractSQL(unittest.TestCase):
    def test_fenced(self):
        self.assertEqual(extract_sql("Here:\n```sql\nSELECT 1;\n```\nDone"), "SELECT 1")

    def test_plain(self):
        self.assertEqual(extract_sql("SQL: SELECT name FROM t WHERE x = 'a;b'; extra"),
                         "SELECT name FROM t WHERE x = 'a;b'")

    def test_none(self):
        self.assertEqual(extract_sql("I don't know"), "")


class TestMetrics(unittest.TestCase):
    def test_relaxed_extra_column(self):
        gold = [("A",), ("B",)]
        pred = [("x1", "B"), ("x2", "A")]
        self.assertTrue(relaxed_match(gold, pred))
        self.assertFalse(strict_match(gold, pred))

    def test_missing_row(self):
        self.assertFalse(relaxed_match([("A",), ("B",)], [("A",)]))

    def test_float_tolerance(self):
        self.assertTrue(strict_match([(20.583333,)], [(20.58,)]))
        self.assertTrue(strict_match([(5,)], [(5.0,)]))


class TestAgent(unittest.TestCase):
    def test_parse_step(self):
        t, a, i, f = parse_step("Thought: x\nAction: run_sql\nAction Input: SELECT 1\n")
        self.assertEqual((a, i, f), ("run_sql", "SELECT 1", None))
        t, a, i, f = parse_step("Thought: done\nFinal Answer: 30")
        self.assertEqual((a, f), (None, "30"))

    def test_recovers_from_sql_error(self):
        llm = ScriptedLLM([
            "Thought: find rank\nAction: search_value\nAction Input: майорів",
            "Thought: count\nAction: run_sql\nAction Input: SELECT COUNT(*) FROM teacher WHERE military_rank='майор'",
            "Thought: fix table name\nAction: run_sql\nAction Input: SELECT COUNT(*) FROM teachers WHERE military_rank='майор'",
            "Thought: I now know the final answer\nFinal Answer: 5 майорів",
        ])
        res = SQLAgent(llm, Database()).run("Скільки майорів серед викладачів?")
        self.assertEqual(res.status, "ok")
        self.assertEqual(res.result.rows, [(5,)])
        self.assertEqual(res.llm_calls, 4)
        self.assertIn("ПОМИЛКА", res.trace[1]["observation"])

    def test_final_without_sql_is_rejected(self):
        llm = ScriptedLLM([
            "Thought: I know it\nFinal Answer: 30",
            "Thought: ok\nAction: run_sql\nAction Input: SELECT COUNT(*) FROM teachers",
            "Thought: I now know the final answer\nFinal Answer: 30",
        ])
        res = SQLAgent(llm, Database()).run("Скільки викладачів?")
        self.assertEqual(res.result.rows, [(30,)])
        self.assertEqual(res.llm_calls, 3)

    def test_max_steps(self):
        llm = ScriptedLLM(["Thought: hmm\nAction: describe_table\nAction Input: teachers"] * 3)
        res = SQLAgent(llm, Database(), max_steps=3).run("?")
        self.assertEqual(res.status, "max_steps")

    def test_baseline(self):
        llm = ScriptedLLM(["```sql\nSELECT COUNT(*) FROM teachers;\n```"])
        res = run_baseline("Скільки викладачів?", llm, Database())
        self.assertEqual((res.status, res.result.rows), ("ok", [(30,)]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
