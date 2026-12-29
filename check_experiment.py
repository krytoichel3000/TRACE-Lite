"""Validate the published simulator aggregates and compute micro metrics offline."""
import csv
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "docs" / "experiment.csv"
VARIANTS = (("consensus", "consensus"), ("reserve", "velocity_reserve"))
GROUPS = ("card", "velocity", "takeover")
FIELDS = ("seed", "n", "k", "targets", "consensus", "reserve", "added", "lost") + tuple(
    f"{name}_{suffix}" for name in GROUPS for suffix in ("total", "a", "b")
)
EXPECTED = {
    "n": 797459, "k": 39875, "targets": 3988, "consensus": 1470, "reserve": 2220,
    "added": 847, "lost": 97, "card_total": 500, "card_a": 4, "card_b": 414,
    "velocity_total": 500, "velocity_a": 9, "velocity_b": 374,
    "takeover_total": 500, "takeover_a": 171, "takeover_b": 146,
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def metrics(row, column):
    # Each variant flags exactly k operations, including false positives.
    n, k, positives, tp = row["n"], row["k"], row["targets"], row[column]
    fp, fn = k - tp, positives - tp
    tn = (n - positives) - fp
    require(0 < positives <= n and 0 < k <= n and min(tp, fp, fn, tn) >= 0,
            f"{column}: некорректная матрица ошибок")
    require(tp + fp == k and tp + fn == positives and tp + fp + fn + tn == n,
            f"{column}: не сходятся итоги")
    return tp, fp, fn, tn, tp / k, tp / positives, 2 * tp / (k + positives)


def validate(row):
    n, k, pos = row["n"], row["k"], row["targets"]
    a, b, added, lost = (row[key] for key in ("consensus", "reserve", "added", "lost"))
    require(all(v >= 0 for v in row.values()), "Отрицательный счётчик")
    require(k == (n + 19) // 20, "Ожидался бюджет ceil(n/20)")
    require(b == a + added - lost, "Баланс находок не сходится")
    require(lost <= a and added <= b and a + added <= pos,
            "Некорректное пересечение найденных целей")
    metrics(row, "consensus")
    metrics(row, "reserve")
    for group in GROUPS:
        count, old, new = (row[f"{group}_{suffix}"] for suffix in ("total", "a", "b"))
        require(count <= pos and old <= min(count, a) and new <= min(count, b)
                and new - old <= added and old - new <= lost,
                f"{group}: некорректные счётчики подгруппы")


def load(path=SOURCE):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(tuple(reader.fieldnames or ()) == FIELDS, "Проверьте заголовок CSV")
        rows = []
        for row in reader:
            require(None not in row and all(v and v.isascii() and v.isdecimal()
                                            for v in row.values()),
                    f"Строка {reader.line_num}: нужны целые неотрицательные значения")
            rows.append({key: int(v) for key, v in row.items()})
    require([r["seed"] for r in rows] == [1, 2, 3, 4], "Ожидались seed 1, 2, 3, 4")
    for row in rows:
        try:
            validate(row)
        except ValueError as exc:
            raise ValueError(f"seed {row['seed']}: {exc}") from exc
    total = {key: sum(row[key] for row in rows) for key in FIELDS if key != "seed"}
    for key, expected in EXPECTED.items():
        require(total[key] == expected, f"{key}: ожидалось {expected}, получено {total[key]}")
    # Sum the per-run counts before computing ratios, without re-rounding the budget.
    for column, _ in VARIANTS:
        summed = tuple(map(sum, zip(*(metrics(r, column)[:4] for r in rows))))
        require(metrics(total, column)[:4] == summed, f"{column}: не сходятся micro-итоги")
    return rows, total


def main():
    rows, total = load()
    print("fraud-synth-bench | 5% проверок с округлением вверх в каждом запуске")
    print("seed   вариант                n      k   цели  доля целей    TP     FP    FN      TN  precision   recall      F1")
    for row in [*rows, total]:
        for column, name in VARIANTS:
            tp, fp, fn, tn, precision, recall, f1 = metrics(row, column)
            print(f"{row.get('seed','micro')!s:<6} {name:<17} {row['n']:7} {row['k']:6} "
                  f"{row['targets']:6} {row['targets']/row['n']:10.3%} {tp:5} {fp:6} {fn:5} "
                  f"{tn:7} {precision:10.2%} {recall:8.2%} {f1:7.2%}")
    a, b = total["consensus"], total["reserve"]
    print(f"При том же бюджете {total['k']} нашли {total['added']} новых целей, "
          f"потеряли {total['lost']} прежних. Изменение TP {b-a:+d} ({b/a-1:+.2%}).")
    print("Захват счёта: 171 → 146 из 500. Общий прирост не гарантирует улучшения по каждой схеме.")
    print("Проверена арифметика агрегатов четырёх запусков одного симулятора. "
          "Повторного расчёта модели нет. Для конкурсного CSV метки недоступны.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, csv.Error) as exc:
        raise SystemExit(f"Ошибка проверки: {exc}") from None
