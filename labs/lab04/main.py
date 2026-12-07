"""CLI: перегляд запису NVD за ідентифікатором CVE і формування JSON-звіту."""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import requests

from labs.lab04 import analysis, api_client
from shared.student import VARIANT_NUMBER

CVE_PATTERN = re.compile(r"CVE-[0-9]{4}-[0-9]{4,}")


def load_response(path: Path) -> Any:
    """Читає локальну відповідь NVD у форматі UTF-8 JSON."""
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def _cve_id(value: str) -> str:
    if not CVE_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "очікується ідентифікатор у форматі CVE-РРРР-NNNN"
        )
    return value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m labs.lab04.main",
        description="Перегляд запису NVD та аналіз CVSS v3.1 за варіантом.",
    )
    parser.add_argument("--cve", required=True, type=_cve_id, help="ідентифікатор CVE")
    parser.add_argument(
        "--input", type=Path, help="локальний JSON-файл відповіді NVD (без мережі)"
    )
    return parser


def _error(message: str) -> None:
    print(f"Помилка: {message}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """Точка входу CLI; повертає код завершення 0, 1 або 2."""
    variant = VARIANT_NUMBER
    if (
        isinstance(variant, bool)
        or not isinstance(variant, int)
        or not 1 <= variant <= 15
    ):
        _error("VARIANT_NUMBER у shared/student.py має бути цілим числом від 1 до 15")
        return 2

    args = _build_parser().parse_args(argv)

    try:
        if args.input is not None:
            payload = load_response(args.input)
        else:
            payload = api_client.fetch_response(args.cve)
    except requests.exceptions.Timeout:
        _error("перевищено час очікування відповіді NVD")
        return 1
    except requests.exceptions.ConnectionError:
        _error("не вдалося з'єднатися з NVD")
        return 1
    except requests.exceptions.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "невідомий"
        _error(f"NVD повернув HTTP-помилку, статус {status}")
        return 1
    except api_client.UnexpectedStatusError as exc:
        _error(f"неочікуваний статус відповіді NVD: {exc.status_code}")
        return 1
    except requests.exceptions.JSONDecodeError:
        _error("відповідь NVD не є коректним JSON")
        return 1
    except requests.exceptions.RequestException as exc:
        _error(f"помилка запиту до NVD ({exc.__class__.__name__})")
        return 1
    except FileNotFoundError:
        _error(f"файл не знайдено: {args.input}")
        return 1
    except UnicodeDecodeError:
        _error("файл не є текстом у кодуванні UTF-8")
        return 1
    except json.JSONDecodeError:
        _error("файл містить некоректний JSON")
        return 1
    except OSError as exc:
        _error(f"не вдалося прочитати файл ({exc.__class__.__name__})")
        return 1

    try:
        record = analysis.extract_record(payload, args.cve)
        report = analysis.build_report(record, args.cve, variant)
    except ValueError as exc:
        _error(f"некоректна структура даних: {exc}")
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
