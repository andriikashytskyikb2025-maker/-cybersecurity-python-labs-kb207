"""Перевірка відповіді NVD і правило аналізу за варіантом."""

import math
from typing import Any

ALLOWED_VALUES: dict[str, frozenset[str]] = {
    "attackVector": frozenset({"NETWORK", "ADJACENT_NETWORK", "LOCAL", "PHYSICAL"}),
    "attackComplexity": frozenset({"LOW", "HIGH"}),
    "privilegesRequired": frozenset({"NONE", "LOW", "HIGH"}),
    "userInteraction": frozenset({"NONE", "REQUIRED"}),
    "scope": frozenset({"UNCHANGED", "CHANGED"}),
    "confidentialityImpact": frozenset({"NONE", "LOW", "HIGH"}),
    "integrityImpact": frozenset({"NONE", "LOW", "HIGH"}),
    "availabilityImpact": frozenset({"NONE", "LOW", "HIGH"}),
}

# Варіант -> (поріг T, поле field, значення expected)
RULES: dict[int, tuple[float, str, str]] = {
    1: (7.0, "attackVector", "NETWORK"),
    2: (8.0, "attackComplexity", "LOW"),
    3: (7.0, "privilegesRequired", "NONE"),
    4: (8.0, "userInteraction", "NONE"),
    5: (7.0, "confidentialityImpact", "HIGH"),
    6: (7.0, "integrityImpact", "HIGH"),
    7: (7.0, "availabilityImpact", "HIGH"),
    8: (9.0, "scope", "CHANGED"),
    9: (5.0, "attackVector", "LOCAL"),
    10: (6.0, "privilegesRequired", "LOW"),
    11: (6.0, "userInteraction", "REQUIRED"),
    12: (6.0, "confidentialityImpact", "LOW"),
    13: (6.0, "integrityImpact", "LOW"),
    14: (6.0, "availabilityImpact", "LOW"),
    15: (8.0, "attackComplexity", "HIGH"),
}

_MISSING = object()


class NvdDataError(ValueError):
    """Порушення контракту даних NVD або правила варіанта."""


def _optional_str(container: dict, key: str, where: str) -> str | None:
    """Відсутнє поле -> None; наявне має бути непорожнім рядком."""
    if key not in container:
        return None
    value = container[key]
    if not isinstance(value, str) or not value.strip():
        raise NvdDataError(f"{where}.{key} має бути непорожнім рядком")
    return value


def _is_valid_score(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0 <= value <= 10
    )


def _pick_description(cve: dict) -> str | None:
    if "descriptions" not in cve:
        return None
    descriptions = cve["descriptions"]
    if not isinstance(descriptions, list):
        raise NvdDataError("cve.descriptions має бути списком")
    for item in descriptions:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("lang"), str)
            or not isinstance(item.get("value"), str)
        ):
            raise NvdDataError("Елемент descriptions має містити рядки lang і value")
    for item in descriptions:
        if item["lang"] == "en" and item["value"].strip():
            return item["value"]
    return None


def _pick_metric(cve: dict) -> dict | None:
    """Повертає вибраний елемент cvssMetricV31 або None, якщо оцінки немає."""
    if "metrics" not in cve:
        return None
    metrics = cve["metrics"]
    if not isinstance(metrics, dict):
        raise NvdDataError("cve.metrics має бути словником")
    if "cvssMetricV31" not in metrics:
        return None
    items = metrics["cvssMetricV31"]
    if not isinstance(items, list):
        raise NvdDataError("metrics.cvssMetricV31 має бути списком")
    if not items:
        return None
    if not all(isinstance(item, dict) for item in items):
        raise NvdDataError("Елементи cvssMetricV31 мають бути словниками")
    for item in items:
        if item.get("type") == "Primary":
            return item
    return items[0]


def extract_record(payload: Any, cve_id: str) -> dict | None:
    """Перевіряє відповідь NVD і повертає внутрішній запис або None (не знайдено).

    Формат запису (словник):
        status: str | None        — vulnStatus;
        description: str | None   — перший непорожній англійський опис;
        metric: dict | None       — вибрана оцінка v3.1 у вигляді
            {"source", "version", "vector", "score", "cvss_data"}
            або None, якщо оцінки немає чи статус Rejected/відсутній.
    cvss_data — посилання на словник cvssData (лише для читання).
    Порушення контракту -> ValueError. payload не змінюється.
    """
    if not isinstance(payload, dict):
        raise NvdDataError("Відповідь має бути JSON-об'єктом")
    vulns = payload.get("vulnerabilities", _MISSING)
    if not isinstance(vulns, list):
        raise NvdDataError("Поле vulnerabilities має бути списком")
    if len(vulns) == 0:
        return None
    if len(vulns) > 1:
        raise NvdDataError("Очікувано не більше одного запису vulnerabilities")
    item = vulns[0]
    if not isinstance(item, dict) or not isinstance(item.get("cve"), dict):
        raise NvdDataError("Елемент vulnerabilities має містити словник cve")
    cve = item["cve"]
    if cve.get("id") != cve_id:
        raise NvdDataError("cve.id не збігається із запитаним ідентифікатором")

    status = _optional_str(cve, "vulnStatus", "cve")
    description = _pick_description(cve)
    record: dict = {"status": status, "description": description, "metric": None}
    if status is None or status == "Rejected":
        return record

    chosen = _pick_metric(cve)
    if chosen is None:
        return record
    cvss_data = chosen.get("cvssData")
    if not isinstance(cvss_data, dict):
        raise NvdDataError("cvssData має бути словником")
    score = cvss_data.get("baseScore", _MISSING)
    if score is _MISSING or not _is_valid_score(score):
        raise NvdDataError("baseScore має бути скінченним числом від 0 до 10")
    version = _optional_str(cvss_data, "version", "cvssData")
    if version is not None and version != "3.1":
        raise NvdDataError("cvssData.version має дорівнювати 3.1")
    record["metric"] = {
        "source": _optional_str(chosen, "source", "cvssMetricV31"),
        "version": version,
        "vector": _optional_str(cvss_data, "vectorString", "cvssData"),
        "score": score,
        "cvss_data": cvss_data,
    }
    return record


def build_report(record: dict | None, cve_id: str, variant: int) -> dict:
    """Застосовує правило варіанта до запису й повертає словник звіту."""
    if isinstance(variant, bool) or variant not in RULES:
        raise NvdDataError("Номер варіанта має бути цілим числом від 1 до 15")
    threshold, field, expected = RULES[variant]
    report: dict = {
        "cve_id": cve_id,
        "variant": variant,
        "description": None,
        "vuln_status": None,
        "cvss_version": None,
        "score": None,
        "score_source": None,
        "vector": None,
        "rule": {"threshold": threshold, "field": field, "expected": expected},
        "observed": None,
        "decision": "not_found",
    }
    if record is None:
        return report

    report["description"] = record.get("description")
    report["vuln_status"] = record.get("status")
    if record.get("status") == "Rejected":
        report["decision"] = "rejected"
        return report
    metric = record.get("metric")
    if record.get("status") is None or metric is None:
        report["decision"] = "insufficient_data"
        return report

    report["cvss_version"] = metric["version"]
    report["score"] = metric["score"]
    report["score_source"] = metric["source"]
    report["vector"] = metric["vector"]

    cvss_data = metric["cvss_data"]
    if field not in cvss_data:
        report["decision"] = "insufficient_data"
        return report
    observed = cvss_data[field]
    if not isinstance(observed, str) or observed not in ALLOWED_VALUES[field]:
        raise NvdDataError(f"Недопустиме значення cvssData.{field}")
    report["observed"] = observed

    if metric["score"] >= threshold and observed == expected:
        report["decision"] = "review"
    else:
        report["decision"] = "other"
    return report
