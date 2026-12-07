"""Модульні тести перевірки даних і правила варіанта 1 (score >= 7.0, AV = NETWORK)."""

import copy
import math

import pytest

from labs.lab04.analysis import build_report, extract_record

CVE_ID = "CVE-2099-10001"
VARIANT = 1


def run(payload):
    return build_report(extract_record(payload, CVE_ID), CVE_ID, VARIANT)


def test_sample_gives_full_report(payload):
    assert run(payload) == {
        "cve_id": CVE_ID,
        "variant": 1,
        "description": "Synthetic vulnerability for offline API testing.",
        "vuln_status": "Analyzed",
        "cvss_version": "3.1",
        "score": 9.8,
        "score_source": "nvd@nist.gov",
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "rule": {"threshold": 7.0, "field": "attackVector", "expected": "NETWORK"},
        "observed": "NETWORK",
        "decision": "review",
    }


@pytest.mark.parametrize(
    "score, expected",
    [(6.9, "other"), (7.0, "review"), (7, "review"), (7.1, "review"), (10, "review")],
)
def test_threshold_boundary(payload, cvss, score, expected):
    cvss["baseScore"] = score
    assert run(payload)["decision"] == expected


@pytest.mark.parametrize("vector", ["ADJACENT_NETWORK", "LOCAL", "PHYSICAL"])
def test_other_vector_with_high_score(payload, cvss, vector):
    cvss["baseScore"] = 10.0
    cvss["attackVector"] = vector
    report = run(payload)
    assert report["decision"] == "other"
    assert report["observed"] == vector


def test_not_found(payload):
    payload["vulnerabilities"] = []
    report = run(payload)
    assert report["decision"] == "not_found"
    assert report["rule"] == {
        "threshold": 7.0,
        "field": "attackVector",
        "expected": "NETWORK",
    }
    for key in (
        "description",
        "vuln_status",
        "cvss_version",
        "score",
        "score_source",
        "vector",
        "observed",
    ):
        assert report[key] is None


def test_rejected_ignores_high_score(payload, cve):
    cve["vulnStatus"] = "Rejected"
    report = run(payload)
    assert report["decision"] == "rejected"
    assert report["vuln_status"] == "Rejected"
    assert report["description"] == "Synthetic vulnerability for offline API testing."
    assert report["score"] is None
    assert report["observed"] is None


def test_missing_status_is_insufficient(payload, cve):
    del cve["vulnStatus"]
    report = run(payload)
    assert report["decision"] == "insufficient_data"
    assert report["vuln_status"] is None
    assert report["score"] is None


@pytest.mark.parametrize("variant", ["no_metrics", "no_v31", "empty_v31"])
def test_missing_score_is_insufficient(payload, cve, variant):
    if variant == "no_metrics":
        del cve["metrics"]
    elif variant == "no_v31":
        cve["metrics"] = {"cvssMetricV2": []}
    else:
        cve["metrics"]["cvssMetricV31"] = []
    report = run(payload)
    assert report["decision"] == "insufficient_data"
    assert report["score"] is None


def test_missing_variant_field_is_insufficient(payload, cvss):
    del cvss["attackVector"]
    report = run(payload)
    assert report["decision"] == "insufficient_data"
    assert report["score"] == 9.8
    assert report["observed"] is None


@pytest.mark.parametrize("bad", [None, "network", "ADJACENT", 1, ["NETWORK"]])
def test_bad_variant_field_raises(payload, cvss, bad):
    cvss["attackVector"] = bad
    with pytest.raises(ValueError):
        run(payload)


@pytest.mark.parametrize(
    "bad", ["9.8", True, False, None, -0.1, 10.1, math.inf, math.nan]
)
def test_bad_score_raises(payload, cvss, bad):
    cvss["baseScore"] = bad
    with pytest.raises(ValueError):
        run(payload)


def test_missing_score_value_raises(payload, cvss):
    del cvss["baseScore"]
    with pytest.raises(ValueError):
        run(payload)


def _metric(source, metric_type, score, vector):
    return {
        "source": source,
        "type": metric_type,
        "cvssData": {"version": "3.1", "baseScore": score, "attackVector": vector},
    }


def test_primary_has_priority_over_earlier_secondary(payload, cve):
    cve["metrics"]["cvssMetricV31"] = [
        _metric("secondary@example.invalid", "Secondary", 9.0, "NETWORK"),
        _metric("primary@example.invalid", "Primary", 5.0, "NETWORK"),
        _metric("primary2@example.invalid", "Primary", 9.9, "NETWORK"),
    ]
    report = run(payload)
    assert report["score_source"] == "primary@example.invalid"
    assert report["score"] == 5.0
    assert report["decision"] == "other"


def test_first_metric_without_primary(payload, cve):
    cve["metrics"]["cvssMetricV31"] = [
        _metric("first@example.invalid", "Secondary", 8.0, "NETWORK"),
        _metric("second@example.invalid", "Secondary", 2.0, "LOCAL"),
    ]
    report = run(payload)
    assert report["score_source"] == "first@example.invalid"
    assert report["decision"] == "review"


def test_optional_fields_absent_become_none(payload, cve, cvss):
    del cvss["version"]
    del cvss["vectorString"]
    del cve["metrics"]["cvssMetricV31"][0]["source"]
    del cve["descriptions"]
    report = run(payload)
    assert report["cvss_version"] is None
    assert report["vector"] is None
    assert report["score_source"] is None
    assert report["description"] is None
    assert report["decision"] == "review"


def test_description_picks_first_nonempty_english(payload, cve):
    cve["descriptions"] = [
        {"lang": "es", "value": "Descripción"},
        {"lang": "en", "value": "   "},
        {"lang": "en", "value": "Second English"},
    ]
    assert run(payload)["description"] == "Second English"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(vulnerabilities=None),
        lambda p: p.pop("vulnerabilities"),
        lambda p: p["vulnerabilities"].append(copy.deepcopy(p["vulnerabilities"][0])),
        lambda p: p["vulnerabilities"][0].pop("cve"),
        lambda p: p["vulnerabilities"][0]["cve"].update(id="CVE-2099-99999"),
        lambda p: p["vulnerabilities"][0]["cve"].update(vulnStatus=""),
        lambda p: p["vulnerabilities"][0]["cve"].update(descriptions={"lang": "en"}),
        lambda p: p["vulnerabilities"][0]["cve"].update(metrics=None),
        lambda p: p["vulnerabilities"][0]["cve"]["metrics"].update(cvssMetricV31=None),
        lambda p: p["vulnerabilities"][0]["cve"]["metrics"].update(cvssMetricV31=[1]),
        lambda p: p["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0].update(
            cvssData=None
        ),
        lambda p: p["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0][
            "cvssData"
        ].update(version="3.0"),
        lambda p: p["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0][
            "cvssData"
        ].update(vectorString=""),
        lambda p: p["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0].update(
            source=None
        ),
    ],
)
def test_structure_errors_raise(payload, mutate):
    mutate(payload)
    with pytest.raises(ValueError):
        run(payload)


def test_payload_is_not_a_dict():
    with pytest.raises(ValueError):
        extract_record([], CVE_ID)


def test_payload_not_modified(payload):
    original = copy.deepcopy(payload)
    run(payload)
    assert payload == original


@pytest.mark.parametrize("variant", [0, 16, True])
def test_build_report_rejects_bad_variant(variant):
    with pytest.raises(ValueError):
        build_report(None, CVE_ID, variant)
