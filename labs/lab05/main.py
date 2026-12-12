"""Точка входу лабораторної роботи №5.

Запуск із кореня репозиторію:
    python -m labs.lab05.main --input-dir labs/lab05/data/variant_01 \
        --output-dir labs/lab05/results/run_01
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from labs.lab05.analysis import (
    AnalysisResult,
    CalculationError,
    NoValidRowsError,
    analyze,
    conclusion,
)
from labs.lab05.parsing import RAW_COLUMNS, InputDataError, load_raw_table
from shared.student import VARIANT_NUMBER

OUTPUT_FILES = ("clean.csv", "rejected.csv", "group_summary.csv", "summary.json")


@dataclass(frozen=True)
class VariantSettings:
    number: int
    domain: str
    x_label: str
    y_label: str
    threshold: int | float


VARIANT_SETTINGS = {
    1: VariantSettings(
        number=1,
        domain="Каталог товарів: товар",
        x_label="Маса, г",
        y_label="Ціна, грн",
        threshold=1000,
    ),
}


class OutputError(Exception):
    """Каталог результатів непридатний або запис не вдався."""


def get_settings(variant: int) -> VariantSettings:
    try:
        return VARIANT_SETTINGS[variant]
    except KeyError:
        raise InputDataError(
            f"Для VARIANT_NUMBER = {variant} немає налаштувань у "
            f"labs/lab05/main.py (реалізовано варіанти: {sorted(VARIANT_SETTINGS)})"
        ) from None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Лабораторна №5: HTML → очищення → зведення та кореляція."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        required=True,
        help="Каталог із page_1.html і page_2.html",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Новий або порожній каталог для результатів",
    )
    return parser.parse_args(argv)


def check_output_dir(output_dir: Path) -> None:
    """Перевіряє, що каталог результатів новий або порожній (нічого не пише)."""
    if output_dir.exists():
        if not output_dir.is_dir():
            raise OutputError(f"Шлях результатів не є каталогом: {output_dir}")
        if any(output_dir.iterdir()):
            raise OutputError(
                f"Каталог результатів непорожній: {output_dir}. "
                "Виберіть новий або порожній каталог — наявні файли не перезаписуються."
            )


def write_outputs(result: AnalysisResult, output_dir: Path) -> None:
    """Записує чотири вихідні файли у UTF-8."""
    try:
        output_dir.mkdir(parents=True, exist_ok=True)

        clean = result.clean.copy()
        clean["observed_at"] = clean["observed_at"].dt.strftime("%Y-%m-%d")
        clean.to_csv(output_dir / "clean.csv", index=False, encoding="utf-8")

        result.rejected.reindex(columns=[*RAW_COLUMNS, "reason"]).to_csv(
            output_dir / "rejected.csv", index=False, encoding="utf-8"
        )
        result.groups.to_csv(
            output_dir / "group_summary.csv", index=False, encoding="utf-8"
        )
        with (output_dir / "summary.json").open("w", encoding="utf-8") as file:
            json.dump(
                result.summary, file, ensure_ascii=False, indent=2, allow_nan=False
            )
            file.write("\n")
    except (OSError, ValueError) as error:
        raise OutputError(
            f"Не вдалося записати результати в {output_dir}: {error}. "
            "Результат неповний."
        ) from error


def run(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        settings = get_settings(VARIANT_NUMBER)
        check_output_dir(args.output_dir)
        raw = load_raw_table(args.input_dir)
        result = analyze(raw, settings.number, settings.threshold)
        write_outputs(result, args.output_dir)
    except (InputDataError, CalculationError, NoValidRowsError, OutputError) as error:
        print(f"Помилка: {error}", file=sys.stderr)
        return 1

    quality = result.summary["quality"]
    print(f"Варіант {settings.number}: {settings.domain}")
    print(
        "Якість даних: "
        + ", ".join(f"{name}={value}" for name, value in quality.items())
    )
    print(conclusion(result, settings.x_label, settings.y_label))
    print(f"Готово: файли {', '.join(OUTPUT_FILES)} записано в {args.output_dir}")
    return 0


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()
