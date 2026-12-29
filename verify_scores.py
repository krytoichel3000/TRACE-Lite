"""Offline check against the score export shipped with the unmodified TRACE Lite v12."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
from unittest.mock import patch

for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "SSLKEYLOGFILE"):
    os.environ.pop(var, None)
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"

from analysis12 import assess

ROOT = Path(__file__).resolve().parent
EXPECTED_INPUT = "f57d66c7ef8f2e77e64d79e9f879df2b64f2c5d379cda4788beb7a5a9ce6ef98"
EXPECTED_EXPORT = "cf7b3d8a6705a65a185f7e1975a1799510ad7fc77fb1ba7ea6d99c80dd3de2cd"


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def read_checked(path, expected):
    value = path.read_bytes()
    require(hashlib.sha256(value).hexdigest() == expected,
            "Контрольная сумма файла отличается от сохранённой версии v12.")
    return value


def table(blob):
    reader = csv.DictReader(io.StringIO(blob.decode("utf-8-sig")))
    require(reader.fieldnames == ["transaction_id", "risk_score"], "Неожиданные столбцы.")
    items = [(r["transaction_id"], int(r["risk_score"])) for r in reader]
    require(len(items) == len(dict(items)) == 1000, "Должно быть 1000 уникальных операций.")
    require(all(0 <= s <= 100 for _, s in items), "Балл вне допустимого диапазона.")
    return items


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=ROOT / "results.csv",
                        help="Путь к исходному results.csv конкурсной версии v12.")
    args = parser.parse_args()
    reference = read_checked(args.baseline, EXPECTED_EXPORT)
    raw = read_checked(ROOT / "transactions.csv", EXPECTED_INPUT)
    with patch("socket.socket.connect", side_effect=RuntimeError("network blocked")), \
         patch("socket.getaddrinfo", side_effect=RuntimeError("DNS blocked")):
        result = assess(raw)
    actual = result["csv"].encode("utf-8")
    before, after = table(reference), table(actual)
    require([k for k, _ in before] == [k for k, _ in after], "Изменился порядок ID.")
    changes = sum(a != b for a, b in zip(before, after, strict=True))
    require([(r["transaction_id"], r["risk_score"]) for r in result["rows"]] == after,
            "Карточки расходятся с выгрузкой.")
    summary = {"baseline": "TRACE Lite v12", "rows": len(after), "changed_scores": changes,
               "T000552": dict(after).get("T000552"), "same_csv_bytes": actual == reference,
               "sha256": hashlib.sha256(actual).hexdigest()}
    print(json.dumps(summary, indent=2))
    require(changes == 0 and actual == reference and summary["T000552"] == 98,
            "Расхождение с проверенной конкурсной версией.")


if __name__ == "__main__":
    main()
