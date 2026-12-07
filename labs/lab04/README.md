# Лабораторна робота №4 — NVD CVE API та pytest

**Варіант 1.** Мережевий вектор атаки:
`score >= 7.0` **і** `cvssData.attackVector == "NETWORK"` (в одній вибраній оцінці CVSS v3.1).

`attackVector` описує, звідки можна атакувати вразливий компонент:
`NETWORK` — віддалено через мережу (найширша поверхня атаки),
`ADJACENT_NETWORK` — із сусідньої мережі, `LOCAL` — з локальним доступом,
`PHYSICAL` — потрібен фізичний доступ.

## Встановлення

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
```

Номер варіанта береться з `shared/student.py` (`VARIANT_NUMBER = 1`).

## Запуск

Локальний режим (без мережі):

```bash
python -m labs.lab04.main --cve CVE-2099-10001 --input labs/lab04/data/nvd_sample.json
```

Мережевий режим (один ручний запит):

```bash
python -m labs.lab04.main --cve CVE-2021-44228
```

Необов'язковий ключ API передається через змінну середовища `NVD_API_KEY`
(HTTP-заголовок `apiKey`, не URL). Ключ у файлах проєкту не зберігається.

```powershell
$env:NVD_API_KEY = "ваш-ключ"   # PowerShell
```

## Коди завершення

| Код | Значення |
|-----|----------|
| 0 | Звіт сформовано (зокрема `not_found`, `insufficient_data`) |
| 1 | Помилка мережі, HTTP, читання файла, JSON або структури даних |
| 2 | Неправильні аргументи або `VARIANT_NUMBER` |

## Формат звіту

JSON-об'єкт у stdout з ключами: `cve_id`, `variant`, `description`, `vuln_status`,
`cvss_version`, `score`, `score_source`, `vector`, `rule`
(`threshold`, `field`, `expected`), `observed`, `decision`.

`decision`: `not_found` → `rejected` → `insufficient_data` → `review` → `other`
(перевіряються в цьому порядку). Для синтетичного файла очікується `review`.

## Перевірка

```bash
python -m pytest labs/lab04/tests -q
ruff check labs/lab04
ruff format --check labs/lab04
```

Тести не звертаються до мережі: `tests/conftest.py` вимикає
`requests.sessions.Session.request` і видаляє `NVD_API_KEY` перед кожним тестом.
