"""Формування наборів запитань для оцінювання (eval/*.json).

Набори зафіксовано ДО першого запуску моделей:
* dev_questions.json  -- 10 запитань для налагодження промптів; з них узято
  3 приклади (few-shot) для обох методів. У тестуванні не використовуються.
* test_questions.json -- 40 запитань основного тестового набору (набір A).
* paraphrase_questions.json -- 20 перефразувань запитань набору A
  (набір B) для перевірки стабільності результату до формулювання.

Для кожного запитання вказано еталонний SQL (gold), складність
(easy / medium / hard), тип запиту та ознаку value_linking -- чи
потрібно зіставити словоформу із запитання зі значенням у БД
(«майорів» -> 'майор').

Запуск: python eval/make_questions.py  (перевіряє, що кожен еталонний
запит виконується і повертає непорожній результат).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

J_TA = ("FROM teaching_assignments ta "
        "JOIN teachers t ON t.teacher_id = ta.teacher_id "
        "JOIN disciplines d ON d.discipline_id = ta.discipline_id "
        "JOIN study_groups g ON g.group_id = ta.group_id ")

# (id, difficulty, type, value_linking, question, gold_sql)
TEST = [
    # ---------------- easy: одна таблиця ----------------
    ("T01", "easy", "агрегація", 0,
     "Скільки всього викладачів працює в навчальному закладі?",
     "SELECT COUNT(*) FROM teachers"),
    ("T02", "easy", "фільтр", 0,
     "Перелічи дисципліни 4-го семестру, з яких складається екзамен.",
     "SELECT name FROM disciplines WHERE semester = 4 AND control_form = 'екзамен'"),
    ("T03", "easy", "фільтр", 1,
     "Скільки кредитів ЄКТС має дисципліна «Методи та системи штучного інтелекту»?",
     "SELECT credits FROM disciplines WHERE name = 'Методи та системи штучного інтелекту'"),
    ("T04", "easy", "фільтр", 0,
     "Які дисципліни передбачають виконання курсової роботи?",
     "SELECT name FROM disciplines WHERE has_course_work = 1"),
    ("T05", "easy", "агрегація", 1,
     "Скільки майорів серед викладачів?",
     "SELECT COUNT(*) FROM teachers WHERE military_rank = 'майор'"),
    ("T06", "easy", "фільтр", 0,
     "Скільки курсантів навчається в групі 243?",
     "SELECT students_count FROM study_groups WHERE number = '243'"),
    ("T07", "easy", "агрегація", 0,
     "Скільки дисциплін мають форму контролю «екзамен»?",
     "SELECT COUNT(*) FROM disciplines WHERE control_form = 'екзамен'"),
    ("T08", "easy", "фільтр", 0,
     "Перелічи вибіркові дисципліни 7-го семестру.",
     "SELECT name FROM disciplines WHERE is_elective = 1 AND semester = 7"),
    ("T09", "easy", "агрегація", 0,
     "Яка середня кількість курсантів у навчальних групах?",
     "SELECT AVG(students_count) FROM study_groups"),
    ("T10", "easy", "фільтр", 0,
     "Які викладачі не мають військового звання?",
     "SELECT full_name FROM teachers WHERE military_rank IS NULL"),
    ("T11", "easy", "фільтр", 1,
     "Скільки годин лекцій передбачено з дисципліни «Бази даних»?",
     "SELECT hours_lectures FROM disciplines WHERE name = 'Бази даних'"),
    ("T12", "easy", "фільтр", 0,
     "Які навчальні групи навчаються на третьому курсі?",
     "SELECT number FROM study_groups WHERE course = 3"),
    # ---------------- medium: дві таблиці, групування ----------------
    ("T13", "medium", "з'єднання", 1,
     "Які дисципліни забезпечує кафедра комп'ютерних наук та інтелектуальних технологій?",
     "SELECT ds.name FROM disciplines ds JOIN departments d ON d.department_id = ds.department_id "
     "WHERE d.number = 22"),
    ("T14", "medium", "групування", 0,
     "Скільки викладачів працює на кожній кафедрі? Виведи номер кафедри і кількість.",
     "SELECT d.number, COUNT(*) FROM teachers t JOIN departments d ON d.department_id = t.department_id "
     "GROUP BY d.number"),
    ("T15", "medium", "фільтр", 1,
     "Хто з викладачів має науковий ступінь доктора технічних наук?",
     "SELECT full_name FROM teachers WHERE academic_degree = 'доктор технічних наук'"),
    ("T16", "medium", "з'єднання", 1,
     "Яка кафедра відповідає за дисципліну «Комп'ютерні мережі»?",
     "SELECT d.name FROM disciplines ds JOIN departments d ON d.department_id = ds.department_id "
     "WHERE ds.name = 'Комп''ютерні мережі'"),
    ("T17", "medium", "з'єднання", 1,
     "Перелічи номери навчальних груп спеціальності «Кібербезпека та захист інформації».",
     "SELECT g.number FROM study_groups g JOIN specialties s ON s.specialty_id = g.specialty_id "
     "WHERE s.name = 'Кібербезпека та захист інформації'"),
    ("T18", "medium", "групування", 0,
     "Скільки дисциплін вивчається в кожному семестрі?",
     "SELECT semester, COUNT(*) FROM disciplines GROUP BY semester"),
    ("T19", "medium", "з'єднання", 0,
     "Яка сумарна кількість кредитів вибіркових дисциплін кафедри № 22?",
     "SELECT SUM(ds.credits) FROM disciplines ds JOIN departments d ON d.department_id = ds.department_id "
     "WHERE d.number = 22 AND ds.is_elective = 1"),
    ("T20", "medium", "вкладений", 0,
     "Які дисципліни мають найбільшу кількість кредитів?",
     "SELECT name FROM disciplines WHERE credits = (SELECT MAX(credits) FROM disciplines)"),
    ("T21", "medium", "з'єднання", 1,
     "На якій кафедрі працює Литвиненко?",
     "SELECT d.name FROM teachers t JOIN departments d ON d.department_id = t.department_id "
     "WHERE t.full_name LIKE 'Литвиненко%'"),
    ("T22", "medium", "з'єднання", 1,
     "Скільки підполковників серед викладачів факультету інформаційних технологій?",
     "SELECT COUNT(*) FROM teachers t JOIN departments d ON d.department_id = t.department_id "
     "JOIN faculties f ON f.faculty_id = d.faculty_id "
     "WHERE t.military_rank = 'підполковник' AND f.name = 'Факультет інформаційних технологій'"),
    ("T23", "medium", "фільтр", 0,
     "Для яких дисциплін обсяг лекцій більший за обсяг практичних занять?",
     "SELECT name FROM disciplines WHERE hours_lectures > hours_practice"),
    ("T24", "medium", "групування", 0,
     "Назви спеціальностей, за якими навчається більше двох груп.",
     "SELECT s.name FROM specialties s JOIN study_groups g ON g.specialty_id = s.specialty_id "
     "GROUP BY s.specialty_id HAVING COUNT(*) > 2"),
    ("T25", "medium", "агрегація", 0,
     "Яка середня кількість кредитів у дисциплін, що завершуються екзаменом?",
     "SELECT AVG(credits) FROM disciplines WHERE control_form = 'екзамен'"),
    ("T26", "medium", "агрегація", 0,
     "Скільки годин самостійної роботи сумарно передбачено для дисциплін 5-го семестру?",
     "SELECT SUM(hours_self) FROM disciplines WHERE semester = 5"),
    ("T27", "medium", "з'єднання", 1,
     "Які викладачі кафедри тактики та загальновійськової підготовки мають військове звання?",
     "SELECT t.full_name FROM teachers t JOIN departments d ON d.department_id = t.department_id "
     "WHERE d.number = 14 AND t.military_rank IS NOT NULL"),
    ("T28", "medium", "групування", 0,
     "Скільки дисциплін забезпечує кожен факультет?",
     "SELECT f.name, COUNT(*) FROM disciplines ds JOIN departments d ON d.department_id = ds.department_id "
     "JOIN faculties f ON f.faculty_id = d.faculty_id GROUP BY f.faculty_id"),
    # ---------------- hard: 3+ таблиці, вкладені запити, заперечення ----------------
    ("T29", "hard", "з'єднання", 1,
     "Хто читає лекції з дисципліни «Методи та системи штучного інтелекту» для групи 243?",
     "SELECT t.full_name " + J_TA +
     "WHERE d.name = 'Методи та системи штучного інтелекту' AND g.number = '243' AND ta.role = 'лектор'"),
    ("T30", "hard", "з'єднання", 0,
     "Які дисципліни вивчає група 243 у 2026/2027 навчальному році?",
     "SELECT DISTINCT d.name " + J_TA + "WHERE g.number = '243'"),
    ("T31", "hard", "з'єднання", 1,
     "Які дисципліни є передумовами для дисципліни «Методи та системи штучного інтелекту»?",
     "SELECT p.name FROM prerequisites pr JOIN disciplines d ON d.discipline_id = pr.discipline_id "
     "JOIN disciplines p ON p.discipline_id = pr.prerequisite_id "
     "WHERE d.name = 'Методи та системи штучного інтелекту'"),
    ("T32", "hard", "з'єднання", 1,
     "Для вивчення яких дисциплін потрібно спершу опанувати машинне навчання?",
     "SELECT d.name FROM prerequisites pr JOIN disciplines d ON d.discipline_id = pr.discipline_id "
     "JOIN disciplines p ON p.discipline_id = pr.prerequisite_id WHERE p.name = 'Машинне навчання'"),
    ("T33", "hard", "групування", 0,
     "Який викладач закріплений за найбільшою кількістю різних навчальних груп?",
     "SELECT t.full_name FROM teaching_assignments ta JOIN teachers t ON t.teacher_id = ta.teacher_id "
     "GROUP BY t.teacher_id ORDER BY COUNT(DISTINCT ta.group_id) DESC LIMIT 1"),
    ("T34", "hard", "вкладений", 0,
     "Які кафедри не забезпечують жодної вибіркової дисципліни?",
     "SELECT name FROM departments WHERE department_id NOT IN "
     "(SELECT department_id FROM disciplines WHERE is_elective = 1)"),
    ("T35", "hard", "групування", 0,
     "Яка кафедра забезпечує дисципліни з найбільшою сумарною кількістю кредитів?",
     "SELECT d.name FROM disciplines ds JOIN departments d ON d.department_id = ds.department_id "
     "GROUP BY d.department_id ORDER BY SUM(ds.credits) DESC LIMIT 1"),
    ("T36", "hard", "з'єднання", 0,
     "Скільки різних викладачів працює з групою 241?",
     "SELECT COUNT(DISTINCT ta.teacher_id) FROM teaching_assignments ta "
     "JOIN study_groups g ON g.group_id = ta.group_id WHERE g.number = '241'"),
    ("T37", "hard", "вкладений", 0,
     "Перелічи дисципліни 6-го семестру, які не мають жодної передумови.",
     "SELECT name FROM disciplines WHERE semester = 6 AND discipline_id NOT IN "
     "(SELECT discipline_id FROM prerequisites)"),
    ("T38", "hard", "з'єднання", 1,
     "Які викладачі у званні підполковника викладають у групі 243?",
     "SELECT DISTINCT t.full_name " + J_TA +
     "WHERE g.number = '243' AND t.military_rank = 'підполковник'"),
    ("T39", "hard", "групування", 0,
     "Яка середня кількість курсантів у групах кожної спеціальності?",
     "SELECT s.name, AVG(g.students_count) FROM study_groups g "
     "JOIN specialties s ON s.specialty_id = g.specialty_id GROUP BY s.specialty_id"),
    ("T40", "hard", "з'єднання", 1,
     "Хто проводить практичні заняття з комп'ютерного зору в групі 241?",
     "SELECT t.full_name " + J_TA +
     "WHERE d.name = 'Комп''ютерний зір' AND g.number = '241' AND ta.role = 'практичні заняття'"),
]

# Набір B: перефразування (id_оригіналу, нове формулювання) -- gold SQL той самий
PARAPHRASES = [
    ("T03", "Який обсяг у кредитах ЄКТС у дисципліни з методів та систем штучного інтелекту?"),
    ("T05", "Скільки викладачів мають звання майор?"),
    ("T06", "Яка чисельність курсантів 243 навчальної групи?"),
    ("T10", "Назви цивільних викладачів, тобто тих, у кого немає військового звання."),
    ("T13", "Перелічи дисципліни, за які відповідає 22 кафедра."),
    ("T15", "Які викладачі є докторами технічних наук?"),
    ("T16", "За якою кафедрою закріплено дисципліну комп'ютерні мережі?"),
    ("T19", "Скільки кредитів разом мають вибіркові дисципліни кафедри номер 22?"),
    ("T21", "Підкажи, до якої кафедри належить викладач Литвиненко."),
    ("T22", "Яка кількість викладачів у званні підполковника на факультеті інформаційних технологій?"),
    ("T23", "У яких дисциплін лекційних годин більше, ніж годин практичних занять?"),
    ("T29", "Хто є лектором з методів та систем штучного інтелекту в 243 групі?"),
    ("T30", "Перелічи предмети, які в поточному 2026/2027 навчальному році вивчає 243 група."),
    ("T31", "Що треба вивчити перед курсом «Методи та системи штучного інтелекту»?"),
    ("T32", "Для яких дисциплін машинне навчання є передумовою?"),
    ("T34", "Назви кафедри, у яких немає вибіркових дисциплін."),
    ("T36", "Яка кількість різних викладачів веде заняття у 241 групі?"),
    ("T37", "Які дисципліни шостого семестру можна вивчати без жодних передумов?"),
    ("T38", "Хто з підполковників веде заняття в групі 243?"),
    ("T40", "Хто веде практичні заняття з комп'ютерного зору у 241 групі?"),
]

DEV = [
    ("D01", "easy", "агрегація", 0, "Скільки дисциплін вивчається у 3-му семестрі?",
     "SELECT COUNT(*) FROM disciplines WHERE semester = 3"),
    ("D02", "medium", "з'єднання", 1, "Які викладачі працюють на кафедрі іноземних мов?",
     "SELECT t.full_name FROM teachers t JOIN departments d ON d.department_id = t.department_id "
     "WHERE d.name LIKE '%іноземних мов%'"),
    ("D03", "hard", "з'єднання", 1,
     "Хто проводить практичні заняття з дисципліни «Бази даних» у групі 253?",
     "SELECT t.full_name " + J_TA +
     "WHERE d.name = 'Бази даних' AND g.number = '253' AND ta.role = 'практичні заняття'"),
    ("D04", "easy", "фільтр", 0, "Які дисципліни читаються у 8-му семестрі?",
     "SELECT name FROM disciplines WHERE semester = 8"),
    ("D05", "easy", "агрегація", 0, "Скільки навчальних груп спеціальності з кодом 122?",
     "SELECT COUNT(*) FROM study_groups g JOIN specialties s ON s.specialty_id = g.specialty_id "
     "WHERE s.code = '122'"),
    ("D06", "medium", "з'єднання", 1, "Хто є начальником кафедри кібербезпеки та захисту інформації?",
     "SELECT t.full_name FROM teachers t JOIN departments d ON d.department_id = t.department_id "
     "WHERE d.number = 21 AND t.position = 'начальник кафедри'"),
    ("D07", "medium", "групування", 0, "Скільки викладачів має кожне військове звання?",
     "SELECT military_rank, COUNT(*) FROM teachers WHERE military_rank IS NOT NULL "
     "GROUP BY military_rank"),
    ("D08", "medium", "фільтр", 1, "Які дисципліни мають диференційований залік?",
     "SELECT name FROM disciplines WHERE control_form = 'диференційований залік'"),
    ("D09", "hard", "з'єднання", 1, "Які дисципліни читає Ткаченко?",
     "SELECT DISTINCT d.name " + J_TA + "WHERE t.full_name LIKE 'Ткаченко%'"),
    ("D10", "hard", "вкладений", 0, "Які дисципліни не є передумовою для жодної іншої дисципліни у 7-му семестрі?",
     "SELECT name FROM disciplines WHERE semester = 7 AND discipline_id NOT IN "
     "(SELECT prerequisite_id FROM prerequisites)"),
]


def to_records(rows):
    return [
        {"id": i, "difficulty": diff, "type": typ, "value_linking": bool(vl),
         "question": q, "gold_sql": sql}
        for i, diff, typ, vl, q, sql in rows
    ]


def main():
    from nl2sql.db import Database
    db = Database()
    test = to_records(TEST)
    by_id = {r["id"]: r for r in test}
    para = []
    for orig, q in PARAPHRASES:
        r = dict(by_id[orig])
        r.update(id=orig + "p", original_id=orig, question=q)
        para.append(r)
    dev = to_records(DEV)

    problems = 0
    for name, recs in (("dev", dev), ("test", test), ("paraphrase", para)):
        for r in recs:
            res = db.execute(r["gold_sql"])
            if not res.ok:
                print(f"[{name}] {r['id']}: ПОМИЛКА {res.error}")
                problems += 1
            elif res.row_count == 0:
                print(f"[{name}] {r['id']}: порожній результат")
                problems += 1
            else:
                r["gold_rows"] = res.row_count
        path = ROOT / "eval" / f"{name}_questions.json"
        path.write_text(json.dumps(recs, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{path.name}: {len(recs)} запитань")
    if problems:
        sys.exit(f"Знайдено проблем: {problems}")
    print("Усі еталонні запити виконуються і повертають непорожній результат.")


if __name__ == "__main__":
    main()
