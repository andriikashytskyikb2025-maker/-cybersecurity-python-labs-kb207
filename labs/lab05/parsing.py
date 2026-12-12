"""Розбір HTML-сторінок лабораторної роботи №5 у первинні записи."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup, Tag

CONTAINER_SELECTOR = "main#measurements"
CARD_SELECTOR = "article.measurement"
PAGE_FILES = ("page_1.html", "page_2.html")
RAW_COLUMNS = [
    "source_file",
    "card_index",
    "record_id",
    "observed_at",
    "group",
    "x",
    "y",
]


class InputDataError(Exception):
    """Вхідний файл відсутній, не читається або має неправильну структуру."""


class PageStructureError(InputDataError):
    """На сторінці немає контейнера з картками або самих карток."""


def _field_text(card: Tag, selector: str) -> str:
    """Повертає текст поля картки або порожній рядок, якщо елемента немає."""
    element = card.select_one(selector)
    if element is None:
        return ""
    return element.get_text(" ", strip=True)


def _attribute(element: Tag | None, name: str) -> str:
    """Повертає значення атрибута без пробілів по краях або порожній рядок."""
    if element is None:
        return ""
    value = element.get(name)
    if value is None:
        return ""
    if isinstance(value, list):  # bs4 повертає список для багатозначних атрибутів
        value = " ".join(value)
    return str(value).strip()


def parse_page(html: str, source_file: str) -> list[dict[str, object]]:
    """Перетворює текст однієї HTML-сторінки на список первинних записів.

    Функція не читає файлів і не перетворює числа: x та y лишаються рядками.
    """
    soup = BeautifulSoup(html, "html.parser")
    container = soup.select_one(CONTAINER_SELECTOR)
    if container is None:
        raise PageStructureError(
            f"{source_file}: не знайдено контейнер {CONTAINER_SELECTOR}"
        )

    cards = container.select(CARD_SELECTOR)
    if not cards:
        raise PageStructureError(
            f"{source_file}: у контейнері {CONTAINER_SELECTOR} немає карток "
            f"{CARD_SELECTOR}"
        )

    records: list[dict[str, object]] = []
    for card_index, card in enumerate(cards, start=1):
        records.append(
            {
                "source_file": source_file,
                "card_index": card_index,
                "record_id": _attribute(card, "data-id"),
                "observed_at": _attribute(card.select_one("time"), "datetime"),
                "group": _field_text(card, ".group"),
                "x": _field_text(card, ".x"),
                "y": _field_text(card, ".y"),
            }
        )
    return records


def read_html(path: Path) -> str:
    """Читає HTML-файл у кодуванні UTF-8 з поясненням помилки."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise InputDataError(f"Файл не знайдено: {path}") from error
    except IsADirectoryError as error:
        raise InputDataError(f"Очікувався файл, а не каталог: {path}") from error
    except UnicodeDecodeError as error:
        raise InputDataError(
            f"Файл не є правильним текстом UTF-8: {path} (байт {error.start})"
        ) from error
    except OSError as error:
        raise InputDataError(f"Не вдалося прочитати файл {path}: {error}") from error


def load_raw_table(input_dir: Path) -> pd.DataFrame:
    """Читає page_1.html і page_2.html та повертає первинну таблицю."""
    if not input_dir.is_dir():
        raise InputDataError(f"Каталог вхідних даних не знайдено: {input_dir}")

    records: list[dict[str, object]] = []
    for file_name in PAGE_FILES:
        html = read_html(input_dir / file_name)
        records.extend(parse_page(html, file_name))
    return pd.DataFrame(records, columns=RAW_COLUMNS)
