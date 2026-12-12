"""Очищення первинної таблиці, групові зведення, NumPy-статистики та кореляція."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

ALLOWED_GROUPS = ("group-1", "group-2", "group-3", "group-4")
MISSING_Y_MARKERS = ("", "—")
DATE_PATTERN = r"\d{4}-\d{2}-\d{2}"
MIN_PAIRS = 3

STATUS_OK = "ok"
STATUS_INSUFFICIENT = "insufficient_data"
STATUS_CONSTANT = "constant_input"


class CalculationError(Exception):
    """Обчислення дало NaN або нескінченність там, де очікувалось число."""


class NoValidRowsError(Exception):
    """Після очищення не залишилося жодного придатного рядка."""


@dataclass
class CleaningResult:
    clean: pd.DataFrame
    rejected: pd.DataFrame
    quality: dict[str, int]


def _as_text(column: pd.Series) -> pd.Series:
    """Приводить стовпець до рядків без пробілів по краях; None → ''."""
    return column.fillna("").astype(str).str.strip()


def _to_number(text: pd.Series) -> pd.Series:
    """Перетворює текст на float: кома → крапка, невдалий текст → NaN."""
    return pd.to_numeric(text.str.replace(",", ".", regex=False), errors="coerce")


def clean_table(raw: pd.DataFrame) -> CleaningResult:
    """Застосовує правила розділу 3.3 у визначеному порядку."""
    raw = raw.reset_index(drop=True)
    record_id = _as_text(raw["record_id"])
    observed_text = _as_text(raw["observed_at"])
    group = _as_text(raw["group"])
    x_text = _as_text(raw["x"])
    y_text = _as_text(raw["y"])

    # 1. Обов'язкові поля.
    observed_at = pd.to_datetime(observed_text, format="%Y-%m-%d", errors="coerce")
    date_ok = observed_text.str.fullmatch(DATE_PATTERN) & observed_at.notna()

    # 2. Числові поля. Пропуск y визначаємо за текстом ДО перетворення.
    x = _to_number(x_text)
    y = _to_number(y_text)
    y_missing = y_text.isin(MISSING_Y_MARKERS)
    x_ok = np.isfinite(x) & (x >= 0)
    y_ok = y_missing | (np.isfinite(y) & (y >= 0))

    checks = [
        (record_id == "", "порожній record_id"),
        (~date_ok, "observed_at не є реальною датою у форматі YYYY-MM-DD"),
        (~group.isin(ALLOWED_GROUPS), "group не входить до group-1 – group-4"),
        (x_text == "", "відсутнє обов'язкове значення x"),
        (~x_ok, "x не є скінченним невід'ємним числом"),
        (~y_ok, "y не є скінченним невід'ємним числом або дозволеним пропуском"),
    ]
    reason = pd.Series("", index=raw.index, dtype=object)
    for failed, message in checks:
        reason = reason.mask((reason == "") & failed.fillna(True), message)

    # 3. Відхилені рядки з первинними полями.
    is_rejected = reason != ""
    rejected = raw.loc[is_rejected].copy()
    rejected["reason"] = reason[is_rejected]

    # 4. Придатні рядки та усунення повторень за record_id.
    valid = pd.DataFrame(
        {
            "source_file": raw["source_file"],
            "card_index": raw["card_index"],
            "record_id": record_id,
            "observed_at": observed_at,
            "group": group,
            "x": x.astype(float),
            "y": y.where(~y_missing).astype(float),
        }
    ).loc[~is_rejected]
    clean = valid.drop_duplicates(subset="record_id", keep="first").reset_index(
        drop=True
    )

    quality = {
        "raw_count": len(raw),
        "rejected_count": int(is_rejected.sum()),
        "duplicate_count": len(valid) - len(clean),
        "clean_count": len(clean),
        "missing_y_count": int(clean["y"].isna().sum()),
    }
    total = (
        quality["rejected_count"] + quality["duplicate_count"] + quality["clean_count"]
    )
    if quality["raw_count"] != total:
        raise CalculationError(
            f"Порушено баланс якості: raw_count={quality['raw_count']}, "
            f"а rejected + duplicate + clean = {total}"
        )
    if clean.empty:
        raise NoValidRowsError("Після очищення не залишилося жодного придатного рядка")

    return CleaningResult(clean=clean, rejected=rejected, quality=quality)


def group_summary(clean: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Будує зведення по групах: кількості, середнє, медіана та відбір y >= T."""
    summary = (
        clean.assign(above=clean["y"] >= threshold)  # NaN >= T дає False
        .groupby("group", sort=True)
        .agg(
            rows=("y", "size"),
            known_y=("y", "count"),
            mean_y=("y", "mean"),
            median_y=("y", "median"),
            above_count=("above", "sum"),
        )
        .reset_index()
    )
    summary["missing_y"] = summary["rows"] - summary["known_y"]
    summary["above_count"] = summary["above_count"].astype(int)
    columns = ["group", "rows", "known_y", "missing_y", "mean_y", "median_y"]
    return summary[[*columns, "above_count"]].sort_values("group", ignore_index=True)


def numpy_summary(clean: pd.DataFrame) -> dict[str, float | None]:
    """Середнє та стандартне відхилення (ddof=0) усіх відомих y."""
    values = clean["y"].dropna().to_numpy(dtype=float)
    if values.size == 0:
        return {"mean_y": None, "std_y": None}
    if not np.all(np.isfinite(values)):
        raise CalculationError("Масив y містить нескінченні значення")

    mean_y = np.mean(values)
    std_y = np.std(values, ddof=0)
    if not (np.isfinite(mean_y) and np.isfinite(std_y)):
        raise CalculationError(
            f"Середнє або стандартне відхилення y не є скінченним: "
            f"mean={mean_y}, std={std_y}"
        )
    return {"mean_y": float(mean_y), "std_y": float(std_y)}


def pearson(x: pd.Series, y: pd.Series) -> dict[str, object]:
    """Кореляція Пірсона для повних пар (x, y) з одного рядка."""
    complete = x.notna() & y.notna()  # одна маска для обох стовпців
    x_values = x[complete].to_numpy(dtype=float)
    y_values = y[complete].to_numpy(dtype=float)
    pairs = int(complete.sum())

    if pairs < MIN_PAIRS:
        return {"pairs": pairs, "r": None, "status": STATUS_INSUFFICIENT}
    if np.ptp(x_values) == 0 or np.ptp(y_values) == 0:
        return {"pairs": pairs, "r": None, "status": STATUS_CONSTANT}

    r = float(stats.pearsonr(x_values, y_values).statistic)
    if not np.isfinite(r):
        raise CalculationError(f"pearsonr повернув нескінченне значення r={r}")
    return {"pairs": pairs, "r": r, "status": STATUS_OK}


def correlations(clean: pd.DataFrame) -> dict[str, object]:
    """Кореляція для всього чистого набору та окремо для кожної групи."""
    by_group = {
        str(name): pearson(part["x"], part["y"])
        for name, part in clean.groupby("group", sort=True)
    }
    return {"overall": pearson(clean["x"], clean["y"]), "by_group": by_group}


def build_summary(
    variant: int,
    threshold: float,
    quality: dict[str, int],
    numbers: dict[str, float | None],
    correlation: dict[str, object],
) -> dict[str, object]:
    """Збирає структуру summary.json лише з чисел Python і None."""
    return {
        "variant": int(variant),
        "threshold": threshold,
        "quality": {key: int(value) for key, value in quality.items()},
        "numpy_summary": numbers,
        "correlation": correlation,
    }


@dataclass
class AnalysisResult:
    clean: pd.DataFrame
    rejected: pd.DataFrame
    groups: pd.DataFrame
    summary: dict[str, object]


def analyze(raw: pd.DataFrame, variant: int, threshold: float) -> AnalysisResult:
    """Повний аналіз первинної таблиці без запису файлів."""
    cleaning = clean_table(raw)
    groups = group_summary(cleaning.clean, threshold)
    summary = build_summary(
        variant,
        threshold,
        cleaning.quality,
        numpy_summary(cleaning.clean),
        correlations(cleaning.clean),
    )
    return AnalysisResult(cleaning.clean, cleaning.rejected, groups, summary)


def _strength(r: float) -> str:
    size = abs(r)
    if size >= 0.7:
        strength = "сильний"
    elif size >= 0.3:
        strength = "помірний"
    else:
        strength = "слабкий"
    direction = "додатний" if r > 0 else "від'ємний"
    return f"{strength} {direction}"


def conclusion(result: AnalysisResult, x_label: str, y_label: str) -> str:
    """Короткий текстовий висновок за завданням 4."""
    threshold = result.summary["threshold"]
    groups = result.groups
    lines = []

    best = groups["above_count"].max()
    leaders = groups.loc[groups["above_count"] == best, "group"].tolist()
    lines.append(
        f"Найбільше записів із y >= {threshold} ({y_label}): {best} — "
        f"{', '.join(leaders)}."
    )

    correlation = result.summary["correlation"]
    overall = correlation["overall"]
    if overall["status"] == STATUS_OK:
        lines.append(
            f"Загалом r = {overall['r']:.3f} за {overall['pairs']} парами: "
            f"{_strength(overall['r'])} лінійний зв'язок між «{x_label}» "
            f"та «{y_label}» (не доводить причинності)."
        )
    else:
        lines.append(f"Загальна кореляція: статус {overall['status']}.")

    for name, item in correlation["by_group"].items():
        if item["status"] == STATUS_OK:
            detail = f"r = {item['r']:.3f} ({_strength(item['r'])})"
        elif item["status"] == STATUS_CONSTANT:
            detail = "constant_input — один зі стовпців сталий, r не визначений"
        else:
            detail = "insufficient_data — менше трьох повних пар"
        lines.append(f"  {name}: {item['pairs']} пар, {detail}")
    return "\n".join(lines)
