"""Клієнт NVD CVE API 2.0: заголовки та один GET-запит."""

import os
from typing import Any

import requests

NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
TIMEOUT = (3.05, 10)


class UnexpectedStatusError(Exception):
    """Сервер повернув статус, відмінний від 200, без HTTP-помилки."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"Неочікуваний статус відповіді: {status_code}")
        self.status_code = status_code


def build_headers() -> dict[str, str]:
    """Повертає заголовки запиту; додає apiKey, якщо NVD_API_KEY непорожній."""
    headers = {"Accept": "application/json"}
    key = os.getenv("NVD_API_KEY")
    if key is not None and key.strip():
        headers["apiKey"] = key.strip()
    return headers


def fetch_response(cve_id: str) -> Any:
    """Виконує один GET-запит до NVD і повертає декодований JSON.

    Піднімає винятки Requests (з'єднання, таймаут, HTTPError, JSONDecodeError)
    або UnexpectedStatusError для статусу, відмінного від 200 (зокрема 3xx).
    """
    response = requests.get(
        NVD_URL,
        params={"cveId": cve_id},
        headers=build_headers(),
        timeout=TIMEOUT,
        allow_redirects=False,
    )
    response.raise_for_status()
    if response.status_code != 200:
        raise UnexpectedStatusError(response.status_code)
    return response.json()
