"""Промпти для базової лінії та агента.

Інструкції написано англійською: невеликі відкриті моделі (phi4-mini тощо)
виконують англомовні інструкції стабільніше, а кирилиця займає в 2-3 рази
більше токенів контексту. Запитання, дані та фінальні відповіді --
українською.

Принцип чесного порівняння: обидва методи отримують ОДНАКОВИЙ текст схеми
та ОДНАКОВІ три приклади «запитання -> SQL» (взяті з dev-набору, а не з
тестового). Агент відрізняється лише циклом ReAct та інструментами.
"""

FEW_SHOT = [
    (
        "Скільки дисциплін вивчається у 3-му семестрі?",
        "SELECT COUNT(*) FROM disciplines WHERE semester = 3;",
    ),
    (
        "Які викладачі працюють на кафедрі іноземних мов?",
        "SELECT t.full_name FROM teachers t "
        "JOIN departments d ON d.department_id = t.department_id "
        "WHERE d.name LIKE '%іноземних мов%';",
    ),
    (
        "Хто проводить практичні заняття з дисципліни «Бази даних» у групі 253?",
        "SELECT t.full_name FROM teaching_assignments ta "
        "JOIN teachers t ON t.teacher_id = ta.teacher_id "
        "JOIN disciplines d ON d.discipline_id = ta.discipline_id "
        "JOIN study_groups g ON g.group_id = ta.group_id "
        "WHERE d.name = 'Бази даних' AND g.number = '253' "
        "AND ta.role = 'практичні заняття';",
    ),
]


def few_shot_block():
    return "\n\n".join(f"Question: {q}\nSQL: {sql}" for q, sql in FEW_SHOT)


BASELINE_SYSTEM = """You are an expert in SQLite. Given the database schema and a question in Ukrainian, write ONE SQLite SELECT query that answers the question.

Database schema:
{schema}

Examples of correct queries for this database:

{examples}

Return only the SQL query in a ```sql code block, without explanations."""


AGENT_SYSTEM = """You are an agent that answers questions about a course catalog stored in a SQLite database. Questions are in Ukrainian; text values in the database are in Ukrainian.

Database schema:
{schema}

Examples of correct queries for this database:

{examples}

You can use these tools:
- search_value: finds which table and column contain a text value. Input: a word or short phrase from the question (a name, a discipline title, a rank...). Use it whenever the question mentions a specific name or value, because words in a Ukrainian question are often in a different grammatical form than in the database (e.g. "майорів" vs 'майор', "криптології" vs 'Криптологія').
- describe_table: shows the columns and 3 example rows of a table. Input: a table name.
- run_sql: executes ONE read-only SQLite SELECT query and shows its result. Input: the SQL query.

Use exactly this format:
Thought: <your reasoning about what to do next>
Action: <one of: search_value, describe_table, run_sql>
Action Input: <the input for the tool>

Then STOP and wait: the system will answer with "Observation: <result>". Repeat Thought/Action/Action Input as needed. When the result of run_sql answers the question, finish with:
Thought: I now know the final answer
Final Answer: <a short answer in Ukrainian>

Rules:
- The LAST query you run with run_sql must be the complete query that answers the question: its result is taken as your answer.
- If run_sql returns an error, or 0 rows when rows are expected, fix the query (check literal values with search_value) and run it again.
- Select only the columns that answer the question (for example full_name or name). Never invent tables or columns.
- You have at most {max_steps} steps.

Example of a complete run:
Question: Хто читає лекції з криптології для групи 242?
Thought: The discipline name is in a different grammatical form. I will look up its exact value.
Action: search_value
Action Input: криптології
Observation: disciplines.name = 'Криптологія'
Thought: Now I join assignments with teachers, disciplines and groups, filtering by the lecturer role.
Action: run_sql
Action Input: SELECT t.full_name FROM teaching_assignments ta JOIN teachers t ON t.teacher_id = ta.teacher_id JOIN disciplines d ON d.discipline_id = ta.discipline_id JOIN study_groups g ON g.group_id = ta.group_id WHERE d.name = 'Криптологія' AND g.number = '242' AND ta.role = 'лектор'
Observation: full_name
{example_answer}
(рядків: 1)
Thought: I now know the final answer
Final Answer: Лекції з криптології для групи 242 читає {example_answer}."""
