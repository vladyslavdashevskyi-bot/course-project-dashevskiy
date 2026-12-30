-- Каталог дисциплін військового навчального закладу (навчальна БД).
-- Цей самий текст схеми (з коментарями) передається мовній моделі.

CREATE TABLE faculties (
    faculty_id   INTEGER PRIMARY KEY,
    name         TEXT NOT NULL                 -- назва факультету
);

CREATE TABLE departments (
    department_id INTEGER PRIMARY KEY,
    number        INTEGER NOT NULL,            -- номер кафедри, напр. 22 ("кафедра № 22")
    name          TEXT NOT NULL,               -- повна назва, напр. 'Кафедра іноземних мов'
    faculty_id    INTEGER NOT NULL REFERENCES faculties(faculty_id)
);

CREATE TABLE teachers (
    teacher_id      INTEGER PRIMARY KEY,
    full_name       TEXT NOT NULL,             -- ПІБ: 'Прізвище Ім'я По батькові'
    military_rank   TEXT,                      -- 'полковник','підполковник','майор','капітан','старший лейтенант'; NULL = цивільний
    position        TEXT NOT NULL,             -- 'начальник кафедри','професор','доцент','старший викладач','викладач'
    academic_degree TEXT,                      -- напр. 'доктор технічних наук','кандидат технічних наук','доктор філософії'; NULL = без ступеня
    department_id   INTEGER NOT NULL REFERENCES departments(department_id)
);

CREATE TABLE specialties (
    specialty_id INTEGER PRIMARY KEY,
    code         TEXT NOT NULL,                -- код спеціальності: '122','125','126','172'
    name         TEXT NOT NULL                 -- напр. 'Комп''ютерні науки'
);

CREATE TABLE study_groups (
    group_id       INTEGER PRIMARY KEY,
    number         TEXT NOT NULL,              -- номер навчальної групи (текст), напр. '243'
    course         INTEGER NOT NULL,           -- курс навчання 1..4
    specialty_id   INTEGER NOT NULL REFERENCES specialties(specialty_id),
    students_count INTEGER NOT NULL            -- кількість курсантів у групі
);

CREATE TABLE disciplines (
    discipline_id   INTEGER PRIMARY KEY,
    code            TEXT NOT NULL,             -- шифр: 'ОК..' обов'язкова, 'ВК..' вибіркова компонента
    name            TEXT NOT NULL,             -- назва дисципліни
    credits         REAL NOT NULL,             -- кредити ЄКТС (1 кредит = 30 год)
    hours_total     INTEGER NOT NULL,          -- загальний обсяг, год
    hours_lectures  INTEGER NOT NULL,          -- лекції, год
    hours_practice  INTEGER NOT NULL,          -- практичні/групові/лабораторні, год
    hours_self      INTEGER NOT NULL,          -- самостійна робота, год
    control_form    TEXT NOT NULL,             -- 'залік','екзамен','диференційований залік'
    semester        INTEGER NOT NULL,          -- семестр 1..8
    is_elective     INTEGER NOT NULL,          -- 1 = вибіркова, 0 = обов'язкова
    has_course_work INTEGER NOT NULL,          -- 1 = передбачена курсова робота
    department_id   INTEGER NOT NULL REFERENCES departments(department_id)  -- кафедра, що забезпечує
);

CREATE TABLE prerequisites (
    discipline_id   INTEGER NOT NULL REFERENCES disciplines(discipline_id),  -- дисципліна
    prerequisite_id INTEGER NOT NULL REFERENCES disciplines(discipline_id),  -- дисципліна, яку треба вивчити раніше
    PRIMARY KEY (discipline_id, prerequisite_id)
);

CREATE TABLE teaching_assignments (                -- хто що викладає якій групі
    assignment_id INTEGER PRIMARY KEY,
    discipline_id INTEGER NOT NULL REFERENCES disciplines(discipline_id),
    group_id      INTEGER NOT NULL REFERENCES study_groups(group_id),
    teacher_id    INTEGER NOT NULL REFERENCES teachers(teacher_id),
    role          TEXT NOT NULL,               -- 'лектор' або 'практичні заняття'
    academic_year TEXT NOT NULL                -- навчальний рік, у БД лише '2026/2027'
);
