"""Автоматизовані перевірки лабораторної роботи №5 (без звернень до мережі)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from labs.lab05.analysis import (
    NoValidRowsError,
    analyze,
    clean_table,
    group_summary,
    numpy_summary,
    pearson,
)
from labs.lab05.main import run
from labs.lab05.parsing import PageStructureError, parse_page


def card(
    record_id: str | None,
    group: str = "group-1",
    x: str | None = "100",
    y: str | None = "500,00",
    date: str | None = "2026-10-19",
) -> str:
    """Будує одну картку; None означає, що елемента чи атрибута немає."""
    id_attr = f' data-id="{record_id}"' if record_id is not None else ""
    parts = [f'<article class="measurement"{id_attr}>', "<h2>Item <span>1</span></h2>"]
    if date is not None:
        parts.append(f'<time datetime="{date}">Date: {date}</time>')
    parts.append(f'<span class="group"> {group} </span>')
    if x is not None:
        parts.append(f'<span class="x"> {x} </span>')
    if y is not None:
        parts.append(f'<span class="y"> {y} </span>')
    parts.append("</article>")
    return "\n".join(parts)


def page(cards: list[str]) -> str:
    return (
        "<html><body><p>Службовий текст 999</p>"
        '<aside><article class="measurement" data-id="OUT-1">'
        '<span class="group">group-1</span><span class="x">1</span>'
        '<span class="y">1</span></article></aside>'
        f'<main id="measurements">{"".join(cards)}</main>'
        "<footer>Сторінка 1 з 2</footer></body></html>"
    )


def raw_frame(rows: list[dict[str, str]]) -> pd.DataFrame:
    records = []
    for index, row in enumerate(rows, start=1):
        records.append(
            {
                "source_file": "page_1.html",
                "card_index": index,
                "record_id": row.get("record_id", f"T-{index:03d}"),
                "observed_at": row.get("observed_at", "2026-10-19"),
                "group": row.get("group", "group-1"),
                "x": row.get("x", "1"),
                "y": row.get("y", ""),
            }
        )
    return pd.DataFrame(records)


# --- Розбір HTML -----------------------------------------------------------


def test_card_inside_container_is_parsed_and_outside_is_skipped():
    records = parse_page(page([card("V01-001", y=" 1 250,5 ")]), "page_1.html")

    assert records == [
        {
            "source_file": "page_1.html",
            "card_index": 1,
            "record_id": "V01-001",
            "observed_at": "2026-10-19",
            "group": "group-1",
            "x": "100",
            "y": "1 250,5",
        }
    ]


def test_missing_fields_become_empty_strings():
    records = parse_page(page([card(None, x=None, y=None, date=None)]), "p.html")

    assert records[0]["record_id"] == ""
    assert records[0]["observed_at"] == ""
    assert records[0]["x"] == ""
    assert records[0]["y"] == ""


def test_missing_container_raises_structure_error():
    with pytest.raises(PageStructureError):
        parse_page("<html><body><p>Немає даних</p></body></html>", "page_1.html")


def test_empty_container_raises_structure_error():
    with pytest.raises(PageStructureError):
        parse_page('<main id="measurements"></main>', "page_1.html")


# --- Очищення --------------------------------------------------------------


def test_decimal_comma_missing_y_and_bad_y():
    raw = raw_frame(
        [
            {"record_id": "A", "x": "12,5", "y": "1 000"},  # пробіл у числі — помилка
            {"record_id": "B", "x": "12,5", "y": "999,90"},
            {"record_id": "C", "x": "3", "y": "—"},
            {"record_id": "D", "x": "4", "y": ""},
            {"record_id": "E", "x": "5", "y": "abc"},
        ]
    )

    result = clean_table(raw)

    assert result.clean["record_id"].tolist() == ["B", "C", "D"]
    assert result.clean["x"].tolist() == [12.5, 3.0, 4.0]
    assert result.clean.loc[0, "y"] == pytest.approx(999.9)
    assert result.clean["y"].isna().tolist() == [False, True, True]
    assert result.rejected["record_id"].tolist() == ["A", "E"]
    assert (result.rejected["reason"] != "").all()
    assert result.quality["missing_y_count"] == 2


@pytest.mark.parametrize(
    "row",
    [
        {"record_id": " "},
        {"observed_at": "2026-02-30"},
        {"observed_at": "2026-1-05"},
        {"observed_at": "19.10.2026"},
        {"group": "group-5"},
        {"x": ""},
        {"x": "-1"},
        {"x": "inf"},
        {"y": "NaN"},
        {"y": "-0,5"},
    ],
)
def test_invalid_rows_are_rejected(row):
    raw = raw_frame([{"record_id": "OK", "x": "0", "y": "0"}, row])

    result = clean_table(raw)

    assert result.clean["record_id"].tolist() == ["OK"]
    assert result.quality["rejected_count"] == 1


def test_zero_is_known_value():
    result = clean_table(raw_frame([{"x": "0", "y": "0"}]))

    assert result.clean.loc[0, "y"] == 0.0
    assert result.quality["missing_y_count"] == 0


def test_duplicate_id_keeps_first_valid_row():
    raw = raw_frame(
        [
            {"record_id": "A", "y": "abc"},  # непридатний, тому не «перша поява»
            {"record_id": "A", "x": "2", "y": "20"},
            {"record_id": "A", "x": "3", "y": "30"},
            {"record_id": "B", "x": "4", "y": "40"},
        ]
    )

    result = clean_table(raw)

    assert result.clean["record_id"].tolist() == ["A", "B"]
    assert result.clean.loc[0, "x"] == 2.0
    assert result.clean.loc[0, "card_index"] == 2
    assert result.quality == {
        "raw_count": 4,
        "rejected_count": 1,
        "duplicate_count": 1,
        "clean_count": 2,
        "missing_y_count": 0,
    }


def test_no_valid_rows_raises():
    with pytest.raises(NoValidRowsError):
        clean_table(raw_frame([{"y": "abc"}]))


# --- Контрольний приклад 6.2 ----------------------------------------------


def test_control_example():
    raw = raw_frame(
        [
            {"x": "1", "y": "10"},
            {"x": "2", "y": "—"},
            {"x": "3", "y": "30"},
        ]
    )

    result = analyze(raw, variant=1, threshold=30)

    groups = result.groups.to_dict("records")
    assert groups == [
        {
            "group": "group-1",
            "rows": 3,
            "known_y": 2,
            "missing_y": 1,
            "mean_y": pytest.approx(20.0),
            "median_y": pytest.approx(20.0),
            "above_count": 1,
        }
    ]
    assert result.summary == {
        "variant": 1,
        "threshold": 30,
        "quality": {
            "raw_count": 3,
            "rejected_count": 0,
            "duplicate_count": 0,
            "clean_count": 3,
            "missing_y_count": 1,
        },
        "numpy_summary": {"mean_y": pytest.approx(20.0), "std_y": pytest.approx(10.0)},
        "correlation": {
            "overall": {"pairs": 2, "r": None, "status": "insufficient_data"},
            "by_group": {
                "group-1": {"pairs": 2, "r": None, "status": "insufficient_data"}
            },
        },
    }
    json.dumps(result.summary, allow_nan=False)


def test_group_without_known_y():
    clean = clean_table(raw_frame([{"y": ""}, {"y": "—"}])).clean

    summary = group_summary(clean, threshold=30)

    assert summary.loc[0, "above_count"] == 0
    assert np.isnan(summary.loc[0, "mean_y"])
    assert np.isnan(summary.loc[0, "median_y"])
    assert numpy_summary(clean) == {"mean_y": None, "std_y": None}


# --- Кореляція -------------------------------------------------------------


def test_perfect_negative_correlation():
    result = pearson(pd.Series([1.0, 2.0, 3.0]), pd.Series([3.0, 2.0, 1.0]))

    assert result["status"] == "ok"
    assert result["pairs"] == 3
    assert result["r"] == pytest.approx(-1.0)


def test_constant_column_gives_constant_input():
    result = pearson(pd.Series([5.0, 5.0, 5.0]), pd.Series([1.0, 2.0, 3.0]))

    assert result == {"pairs": 3, "r": None, "status": "constant_input"}


def test_pairs_are_selected_with_one_mask():
    x = pd.Series([1.0, np.nan, 3.0, 4.0])
    y = pd.Series([2.0, 5.0, np.nan, 8.0])

    assert pearson(x, y) == {"pairs": 2, "r": None, "status": "insufficient_data"}


# --- Повний запуск ---------------------------------------------------------


@pytest.fixture
def input_dir(tmp_path):
    """Невеликий власний набір: 40 карток з тими ж контрольними кількостями."""
    directory = tmp_path / "variant"
    directory.mkdir()
    sizes = {"group-1": 9, "group-2": 9, "group-3": 8, "group-4": 8}
    valid = []
    number = 0
    for group, size in sizes.items():
        for i in range(size):
            number += 1
            x = "500" if group == "group-4" else f"{100 * (i + 1)},5"
            y = "—" if group in ("group-1", "group-2") and i == 0 else f"{700 + 90 * i}"
            valid.append(card(f"T-{number:03d}", group, x, y))
    invalid = [
        card("BAD-1", y="abc"),
        card("BAD-2", x="-3"),
        card("BAD-3", date="2026-02-30"),
        card("BAD-4", group="group-9"),
    ]
    first = valid[:16] + invalid
    second = valid[16:] + [valid[1], valid[20]]
    (directory / "page_1.html").write_text(page(first), encoding="utf-8")
    (directory / "page_2.html").write_text(page(second), encoding="utf-8")
    return directory


def test_full_run_writes_four_files(input_dir, tmp_path, capsys):
    output = tmp_path / "results" / "run_01"

    code = run(["--input-dir", str(input_dir), "--output-dir", str(output)])

    assert code == 0
    assert sorted(p.name for p in output.iterdir()) == [
        "clean.csv",
        "group_summary.csv",
        "rejected.csv",
        "summary.json",
    ]
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert summary["quality"] == {
        "raw_count": 40,
        "rejected_count": 4,
        "duplicate_count": 2,
        "clean_count": 34,
        "missing_y_count": 2,
    }
    assert summary["correlation"]["overall"]["pairs"] == 32
    assert summary["correlation"]["by_group"]["group-4"]["status"] == "constant_input"
    groups = pd.read_csv(output / "group_summary.csv")
    assert groups["rows"].tolist() == [9, 9, 8, 8]
    assert groups["known_y"].tolist() == [8, 8, 8, 8]
    clean = pd.read_csv(output / "clean.csv", dtype={"observed_at": str})
    assert clean["observed_at"].str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()
    rejected = pd.read_csv(output / "rejected.csv")
    assert len(rejected) == 4 and rejected["reason"].notna().all()
    assert "Готово" in capsys.readouterr().out


def test_non_empty_output_dir_is_not_overwritten(input_dir, tmp_path, capsys):
    output = tmp_path / "busy"
    output.mkdir()
    (output / "old.txt").write_text("старе", encoding="utf-8")

    code = run(["--input-dir", str(input_dir), "--output-dir", str(output)])

    assert code != 0
    assert [p.name for p in output.iterdir()] == ["old.txt"]
    assert "непорожній" in capsys.readouterr().err


def test_missing_file_and_bad_utf8(input_dir, tmp_path, capsys):
    (input_dir / "page_2.html").unlink()
    code = run(["--input-dir", str(input_dir), "--output-dir", str(tmp_path / "a")])
    assert code != 0
    assert "page_2.html" in capsys.readouterr().err
    assert not (tmp_path / "a").exists()

    (input_dir / "page_2.html").write_bytes(b"<main>\xff\xfe</main>")
    code = run(["--input-dir", str(input_dir), "--output-dir", str(tmp_path / "b")])
    assert code != 0
    assert "UTF-8" in capsys.readouterr().err
