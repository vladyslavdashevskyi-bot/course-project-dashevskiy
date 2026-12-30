"""Метрики оцінювання: execution accuracy (точність за результатом виконання).

Запит вважається правильним, якщо результат його виконання збігається з
результатом еталонного (gold) запиту на тій самій БД -- це стандартна
метрика EX бенчмарків Spider та BIRD. Два варіанти:

* strict  -- однакові стовпці й однакова мультимножина рядків;
* relaxed -- (основна метрика) серед стовпців передбаченого результату
  можна вибрати проєкцію, що дає рівно еталонну мультимножину рядків.
  Тобто зайвий стовпець (напр., шифр дисципліни поруч із назвою) не
  вважається помилкою, а пропущений чи хибний рядок -- вважається.

Дійсні числа порівнюються з точністю до одного знака після коми
(середнє 20.583 і округлене моделлю 20.58 чи 20.6 -- однакові).
Порядок рядків не враховується (жодне тестове запитання не вимагає
певного впорядкування, крім вибору «найбільшого» -- там LIMIT 1 і так
дає один рядок).
"""
from collections import Counter
from itertools import product

from .db import norm_text


def norm_value(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        f = round(float(v), 1)   # 20.583 і 20.58 і 20.6 вважаються однаковими
        return int(f) if f == int(f) else f
    if isinstance(v, bytes):
        return v.hex()
    s = str(v).strip()
    # число, збережене як текст ('243') не плутаємо з числом 243 --
    # але порівнюємо '5.0' і 5 однаково
    try:
        f = round(float(s.replace(",", ".")), 1)
        return int(f) if f == int(f) else f
    except ValueError:
        return norm_text(s)


def norm_rows(rows):
    return [tuple(norm_value(v) for v in r) for r in rows]


def strict_match(gold_rows, pred_rows):
    g, p = norm_rows(gold_rows), norm_rows(pred_rows)
    if g and p and len(g[0]) != len(p[0]):
        return False
    return Counter(g) == Counter(p)


def relaxed_match(gold_rows, pred_rows, max_combinations=5000):
    g, p = norm_rows(gold_rows), norm_rows(pred_rows)
    if len(g) != len(p):
        return False
    if not g:
        return True  # обидва порожні
    n_g, n_p = len(g[0]), len(p[0])
    if n_p < n_g:
        return False
    gold_counter = Counter(g)
    gold_cols = [Counter(r[j] for r in g) for j in range(n_g)]
    pred_cols = [Counter(r[k] for r in p) for k in range(n_p)]
    candidates = []
    for j in range(n_g):
        cand = [k for k in range(n_p) if pred_cols[k] == gold_cols[j]]
        if not cand:
            return False
        candidates.append(cand)
    tried = 0
    for combo in product(*candidates):
        if len(set(combo)) != len(combo):
            continue
        tried += 1
        if tried > max_combinations:
            break
        if Counter(tuple(r[k] for k in combo) for r in p) == gold_counter:
            return True
    return False


def compare(gold_result, pred_result):
    """Повертає словник {'strict': bool, 'relaxed': bool}."""
    if pred_result is None or not pred_result.ok:
        return {"strict": False, "relaxed": False}
    return {
        "strict": strict_match(gold_result.rows, pred_result.rows),
        "relaxed": relaxed_match(gold_result.rows, pred_result.rows),
    }


__all__ = ["compare", "strict_match", "relaxed_match", "norm_value"]
