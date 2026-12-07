"""Тести CLI: локальний режим, помилки, коди завершення."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from labs.lab04 import api_client, main

SAMPLE_PATH = Path(__file__).resolve().parents[1] / "data" / "nvd_sample.json"

CVE_ID = "CVE-2099-10001"


def test_local_run_prints_report(capsys, monkeypatch):
    fetch = Mock()
    monkeypatch.setattr(main.api_client, "fetch_response", fetch)
    code = main.main(["--cve", CVE_ID, "--input", str(SAMPLE_PATH)])
    out, err = capsys.readouterr()
    assert code == 0
    assert err == ""
    report = json.loads(out)
    assert report["decision"] == "review"
    assert report["variant"] == 1
    assert report["observed"] == "NETWORK"
    fetch.assert_not_called()


def test_local_run_not_found(tmp_path, capsys):
    path = tmp_path / "empty.json"
    path.write_text('{"vulnerabilities": []}', encoding="utf-8")
    assert main.main(["--cve", CVE_ID, "--input", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "not_found"


def test_unicode_kept_in_output(tmp_path, capsys, payload, cve):
    cve["descriptions"] = [{"lang": "en", "value": "Тест ünïcode"}]
    path = tmp_path / "u.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    assert main.main(["--cve", CVE_ID, "--input", str(path)]) == 0
    assert "Тест ünïcode" in capsys.readouterr().out


def test_missing_file(tmp_path, capsys):
    code = main.main(["--cve", CVE_ID, "--input", str(tmp_path / "nope.json")])
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert "файл не знайдено" in err
    assert "Traceback" not in err


def test_invalid_json_file(tmp_path, capsys):
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    code = main.main(["--cve", CVE_ID, "--input", str(path)])
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert "некоректний JSON" in err


def test_invalid_structure(tmp_path, capsys):
    path = tmp_path / "s.json"
    path.write_text('{"vulnerabilities": {}}', encoding="utf-8")
    assert main.main(["--cve", CVE_ID, "--input", str(path)]) == 1
    assert "структура" in capsys.readouterr().err


def test_mismatched_cve_id(capsys):
    code = main.main(["--cve", "CVE-2099-10002", "--input", str(SAMPLE_PATH)])
    assert code == 1
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "cve",
    [
        "cve-2099-10001",
        "CVE-99-1234",
        "CVE-2099-123",
        " CVE-2099-10001",
        "CVE-2099-10001x",
    ],
)
def test_bad_cve_argument(cve, capsys):
    with pytest.raises(SystemExit) as info:
        main.main(["--cve", cve, "--input", str(SAMPLE_PATH)])
    assert info.value.code == 2
    assert "CVE" in capsys.readouterr().err


def test_cve_required():
    with pytest.raises(SystemExit) as info:
        main.main([])
    assert info.value.code == 2


@pytest.mark.parametrize("bad", [0, 16, True, "1", 1.0, None])
def test_bad_variant_number(monkeypatch, capsys, bad):
    monkeypatch.setattr(main, "VARIANT_NUMBER", bad)
    code = main.main(["--cve", CVE_ID, "--input", str(SAMPLE_PATH)])
    out, err = capsys.readouterr()
    assert code == 2
    assert out == ""
    assert "VARIANT_NUMBER" in err


def test_network_mode_uses_fetch(monkeypatch, capsys, payload):
    fetch = Mock(return_value=payload)
    monkeypatch.setattr(main.api_client, "fetch_response", fetch)
    assert main.main(["--cve", CVE_ID]) == 0
    fetch.assert_called_once_with(CVE_ID)
    assert json.loads(capsys.readouterr().out)["decision"] == "review"


def _http_error(status):
    response = Mock(spec=requests.Response)
    response.status_code = status
    return requests.exceptions.HTTPError("err", response=response)


@pytest.mark.parametrize(
    "exc, text",
    [
        (requests.exceptions.ConnectTimeout("secret details"), "час очікування"),
        (requests.exceptions.ReadTimeout("secret details"), "час очікування"),
        (requests.exceptions.ConnectionError("secret details"), "з'єднатися"),
        (_http_error(404), "404"),
        (_http_error(503), "503"),
        (api_client.UnexpectedStatusError(302), "302"),
        (requests.exceptions.JSONDecodeError("bad", "{", 1), "JSON"),
    ],
)
def test_network_errors(monkeypatch, capsys, exc, text):
    monkeypatch.setattr(main.api_client, "fetch_response", Mock(side_effect=exc))
    code = main.main(["--cve", CVE_ID])
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert text in err
    assert "secret details" not in err
    assert "Traceback" not in err


def test_full_stack_with_fake_get(monkeypatch, capsys, payload):
    """Справжні main + api_client, підмінено лише requests.get; ключ не виводиться."""
    monkeypatch.setenv("NVD_API_KEY", "fake-key-xyz")
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.json.return_value = payload
    fake_get = Mock(return_value=response)
    monkeypatch.setattr(api_client.requests, "get", fake_get)

    assert main.main(["--cve", CVE_ID]) == 0
    out, err = capsys.readouterr()
    assert json.loads(out)["decision"] == "review"
    assert "fake-key-xyz" not in out + err
    assert fake_get.call_args.kwargs["headers"]["apiKey"] == "fake-key-xyz"
