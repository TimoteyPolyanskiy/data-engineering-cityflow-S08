# CityFlow Data Engineering (student S08)

Навчальний проєкт з дисципліни «Методи та технології інженерії даних» (ЛНУ ім. І. Франка, ФЕП-34). Студент: Полянський Тимотей, `student_id = S08`.
Предметна область — сервіс міських замовлень і доставки **CityFlow**: клієнти, партнерські заклади, товари, замовлення та їхні позиції.
Проєкт розвивається етапами; тут — Лабораторні роботи №1 (профілювання джерел), №2 (PostgreSQL: завантаження, цілісність, транзакції) №3 (аналітичний SQL: CTE, віконні функції, план запиту й індекс), №4 (надійне отримання даних із файлового пакета та REST API), №5 (автоматизований контроль якості: контракт, quarantine, validated) та №6 (аналітичне сховище `dwh`: виміри, факти, SCD Type 1/2).

## Джерела даних
| Пакет | Файли | Каталог |
|---|---|---|
| `cityflow_S08_base_v1.zip` | customers, merchants, products, orders | `data/raw/base_v1/` |
| `cityflow_S08_lab02_relational_v1.zip` | order_items (+ payments, refunds, couriers, deliveries, service_zones — у Лабі 2 не завантажуються) | `data/raw/lab02_relational/` |

SHA-256 архівів і файлів — у `docs/package_checksums.json`. Raw-дані **не** входять до Git; у `data/sample/` лежать малі синтетичні вибірки.

## Схема проєкту (Architecture v0)
![Architecture v0](docs/lab01/architecture_v0.png)

Суцільні лінії — реалізоване в Лабі 1 (CSV → `data/raw/` → ноутбук профілювання → документація; Git зберігає код і документи, але не raw-дані). Пунктир — заплановані компоненти (API, база даних, сховище, трансформації, оркестрація, дашборд).

## Структура
```text
data/raw/ (поза Git), data/sample/lab01/
notebooks/lab01/01_source_profiling.py|.ipynb   # профілювання (jupytext: .py ↔ .ipynb)
src/lab02/{db,ingest,validate,pipeline}.py      # staging, правила приймання, публікація core
sql/lab02/{01_ddl,02_checks}.sql
sql/lab03/00–08_*.sql, 09_report_evidence.sql      # Лаба 3: комплект викладача + власні VIEW у 01 і 03
src/lab04/student.py (моє), main.py, support.py      # Лаба 4: три функції отримання + наданий завантажувач
tools/lab04/ sql/lab04/ tests/lab04/                # Лаба 4: локальний API, таблиці stg/audit, 26 відкритих тестів
lab05/ (комплект ЛР5 без змін), contracts/cityflow_v1.json, pipeline/   # Лаба 5: правила Q01–Q10, журнал, quarantine, validated
sql/lab05/ tests/lab05/                          # Лаба 5: адаптер lab04_stg, перевірки validated, 25 тестів без БД
lab06/ (комплект ЛР6 без змін), pipeline/warehouse.py, sql/lab06/, tests/lab06/   # Лаба 6: dwh, SCD, звірка, 13 тестів
lab07/ (комплект ЛР7 без змін), dbt/, sql/lab07/, scripts/lab07/   # Лаба 7: dbt-моделі, вітрини, інкремент, 49 перевірок
tests/lab02/                                     # правила (без БД) і надійність (з PostgreSQL)
scripts/                                         # підготовка raw, схеми, збір метрик, генерація звітів
docs/lab01/  docs/lab02/  docs/package_checksums.json  docs/report_meta.json
```

## Встановлення й запуск
Потрібні: Python 3.14 (див. `.python-version`), [uv](https://docs.astral.sh/uv/), Docker, `typst` (лише для PDF).
```fish
uv sync                                    # залежності з uv.lock
cp .env.example .env                       # змініть пароль; .env у Git не потрапляє
uv run python scripts/prepare_raw.py <каталог-або-zip-з-архівами-S08>
fish scripts/rebuild_all.fish              # усе: Лаба 1 → PostgreSQL → Лаба 2 → звіти
```
Окремо: `uv run jupytext --to notebook --execute notebooks/lab01/01_source_profiling.py` (Restart & Run All);
`docker compose up -d`; `docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U cityflow_user -d cityflow_s08 < sql/lab02/01_ddl.sql`;
`uv run python -m src.lab02.pipeline`; `uv run pytest tests -v`.

Змінні конфігурації (без секретів): `DATA_RAW_PATH`, `POSTGRES_HOST/PORT/DB/USER/PASSWORD`, `STUDENT_ID`.
Версії (фактичні, з останнього запуску): Python 3.14.7, pandas 3.0.6, psycopg 3.3.6, PostgreSQL сервер 16.15 і клієнт `psql` 16.15 (образ `postgres:16-alpine`).

## Політика Лаби 2
Повний **snapshot**: у транзакції очищуються лише `core.*` (без `CASCADE`) і вставляється прийнятий набір; `stg` і `audit` зберігаються. Правила приймання — `docs/lab02/load_policy.md`, відповідність колонок — `docs/lab02/source_to_target.md`. Кожен CSV-запис має один статус у `audit.row_decisions`; звірка кількостей, ключів і сум окремо за валютою виконується в тій самій транзакції.

## Лаба 3: аналітичний SQL
Читає лише `core` з Лаби 2; нові об'єкти — тільки в схемі `lab03_cf` (`core`, `stg`, `audit` не змінюються).
```fish
docker compose up -d
fish scripts/lab03/run_lab03.fish          # 00→04, 09, потім 05→06 (прогрів + 3)→07→06 (прогрів + 3)→08
```
Скрипт виконує файли в порядку README комплекту й зберігає виводи в `docs/lab03/output/`, плани — у `docs/lab03/plan_before.txt` і `plan_after.txt`, часи й медіани — у `docs/lab03/output/bench_timings.txt`.
Власні рішення: `v_daily_orders` у `sql/lab03/01_daily_report.sql`, `v_running_orders` і `v_latest_customer_order` у `sql/lab03/03_windows.sql`. Період (`lab03_cf.settings`) обирається під час першого запуску й далі не змінюється.

## Лаба 4: файловий пакет і REST API → raw → staging
Нові об'єкти — лише `stg.lab04_records` і `audit.lab04_runs`; `core` і `lab03_cf` не змінюються.

Локальне налаштування (секрети лише у файлах поза Git):
1. Розпакуйте свій `CityFlow_Lab04_S08.zip` так, щоб з'явився `data/lab04_variant/` (каталог у `.gitignore`).
2. `cp data/lab04_variant/credentials.env .env.lab04` і впишіть у `DATABASE_URL` власне підключення (`postgresql://<user>:<password>@localhost:5432/cityflow_s08`). `.env.lab04` у Git не потрапляє; шаблон без значень — `.env.lab04.example`.
3. Залежності вже в `pyproject.toml` (`uv sync`); версії як у `requirements-lab04.txt`.

Порядок запуску з кореня репозиторію (API — в окремому терміналі; перезапуск сервера скидає навчальні збої 429/500):
```fish
docker compose up -d
uv run python tools/lab04/start_api.py                 # термінал 1, лишається працювати
uv run python src/lab04/main.py check                  # термінал 2
uv run python src/lab04/main.py init-db
uv run pytest -q tests/lab04                           # 26 тестів
uv run python src/lab04/main.py file                   # EXTRACTED_ONLY, у БД не пише
uv run python src/lab04/main.py api                    # EXTRACTED_ONLY, raw-сторінки в data/raw/lab04/<run_id>/api
uv run python src/lab04/main.py run --fail-before-commit   # лише ДО першого успішного run: FAILED, 0 нових записів
uv run python src/lab04/main.py run; uv run python src/lab04/main.py verify
uv run python src/lab04/main.py run; uv run python src/lab04/main.py verify   # повтор: inserted = 0
docker compose exec -T postgres psql -U cityflow_user -d cityflow_s08 < sql/lab04/01_verify.sql
uv run python scripts/lab04/check_broken_package.py    # змінений / неповний пакет відхиляється
```
Raw-копії (`data/raw/lab04/<run_id>/`: `source.zip`, `api/page_NNNN.json` + `.meta.json`, `run.json`, `run.log`) у Git не входять. Числа й пояснення — `docs/lab04/results.md`, виводи — `docs/lab04/output/`.

## Лаба 5: контроль якості → quarantine → validated
Нові об'єкти — схеми `quality`, `quarantine`, `validated` (`lab05/05_schema.sql`) і два read-only представлення `lab04_stg.orders` / `lab04_stg.delivery_events` над `stg.lab04_records` (мій комплект ЛР4 зберігав зріз там; `lab05/export_sources.py` використовується без змін). `core`, `stg`, `audit`, `lab03_cf` не змінюються.

Команди (fish, з кореня репозиторію; `DATABASE_URL` береться з `.env.lab04` і не друкується):
```fish
docker compose up -d
set -x DATABASE_URL (string replace "DATABASE_URL=" "" (grep "^DATABASE_URL=" .env.lab04))
uv run python lab05/run_sql.py sql/lab05/00_lab04_stg_views.sql     # 420 замовлень, 4064 події
uv run python lab05/run_sql.py lab05/05_schema.sql
uv run python lab05/export_sources.py --student S08 --out runtime/source_01   # новий каталог для кожного експорту
uv run python lab05/inspect_export.py runtime/source_01
uv run python -m pytest -q tests/lab05                                # 25 passed, без БД
uv run python -m pipeline quality --student S08 --input lab05/test_data/S08/mixed.json --reference-time 2026-09-08T08:00:00Z   # scope test, без публікації
uv run python -m pipeline quality --student S08 --input runtime/source_01 --reference-time 2026-09-08T08:00:00Z   # scope project, публікація
uv run python -m pipeline quality --student S08 --input runtime/source_01 --reference-time 2026-09-08T08:00:00Z --fail-before-commit   # демо: FAILED, validated без змін
uv run python -m pipeline quality --student S08 --input runtime/source_01 --reference-time 2026-10-15T08:00:00Z --dry-run   # Q10, без публікації
docker compose exec -T postgres psql -U cityflow_user -d cityflow_s08 < sql/lab05/01_check_validated.sql
docker compose exec -T postgres psql -U cityflow_user -d cityflow_s08 < sql/lab05/02_quarantine_examples.sql
```
Коди завершення `python -m pipeline quality`: **0** — PASS або WARN (дані опубліковано, якщо scope project); **2** — BLOCKED (Q01 або сутність без жодного прийнятого ключа; validated не змінюється); **1** — FAILED (помилка програми/БД, транзакцію відкочено). Команда друкує `run_id`, статус, кількості й шлях JSON-звіту `runtime/quality_reports/<run_id>.json` (поза Git).
Версії: Python 3.14.8, psycopg 3.3.6, pytest 9.1.1, PostgreSQL 16.15. Числа й пояснення — `docs/lab05/results.md`, виводи — `docs/lab05/output/`.

## Лаба 6: аналітичне сховище `dwh`
Нові об'єкти — схеми `dwh` (наданий `lab06/06_schema.sql`: 4 виміри, 2 факти) і `lab06_input` (`sql/lab06/00_input_tables.sql`: рядки файлів змін). `core` і `validated` лише читаються. Модель і grain — `docs/lab06/model.md`, ERD — `docs/lab06/erd.png`.

```fish
docker compose up -d
set -x DATABASE_URL (string replace "DATABASE_URL=" "" (grep "^DATABASE_URL=" .env.lab04))
uv run python lab06/run_sql.py lab06/06_schema.sql
uv run python lab06/run_sql.py sql/lab06/00_input_tables.sql
uv run python -m pytest -q tests/lab06                                      # 13 passed, без БД
uv run python -m pipeline warehouse --student S08                           # початкове завантаження
uv run python -m pipeline warehouse --student S08 --changes lab06/changes/S08   # Type 1 товари, Type 2 місто клієнта
uv run python -m pipeline warehouse --student S08 --changes lab06/changes/S08   # повтор: 0 нових версій
uv run python -m pipeline warehouse --student S08                           # повтор baseline: стан той самий
uv run python lab06/run_sql.py lab06/06_check_scd.sql                       # три запити, 0 рядків
docker compose exec -T postgres psql -U cityflow_user -d cityflow_s08 < sql/lab06/01_state.sql
docker compose exec -T postgres psql -U cityflow_user -d cityflow_s08 < sql/lab06/02_reconciliation.sql
docker compose exec -T postgres psql -U cityflow_user -d cityflow_s08 < sql/lab06/03_scd_evidence.sql
docker compose exec -T postgres psql -q -U cityflow_user -d cityflow_s08 < sql/lab06/04_reconciliation_csv.sql > docs/lab06/reconciliation.csv
uv run python scripts/lab06/check_stops.py                                  # зупинки; транзакція відкочується
uv run python scripts/lab06/build_erd.py
```
Кожен запуск `pipeline warehouse` — одна транзакція: відсутні ключі вимірів → delta (SCD) → дати (`Europe/Kyiv`) → перевірка, що прийняті ключі не зникли → зіставлення з surrogate keys (версія клієнта за `created_at`) → `UPSERT` фактів з `IS DISTINCT FROM` → звірка ключів і сум за валютами. Код завершення 0 — завантажено; 1 — `FAILED`, усе відкочено (код помилки друкується, напр. `DIMENSION_KEY_NOT_FOUND`, `ORDER_DISAPPEARED`, `SCD2_CONFLICT`). Звіт запуску — `runtime/warehouse_reports/` (поза Git). Числа — `docs/lab06/results.md`, `docs/lab06/scd_evidence.md`, звірка — `docs/lab06/reconciliation.csv`, виводи — `docs/lab06/output/`.

## Лаба 7: dbt-моделі та денні вітрини
Нові об'єкти — схеми `analytics` (робочі моделі й вітрини, target `dev`), `lab07_check` і `lab07_check_result` (ізольована копія трьох замовлень для досліду, target `check`). `dwh` і `validated` лише читаються. Проєкт dbt — `dbt/` (копія `lab07/dbt/` + власні моделі `staging/`, `intermediate/`, `marts/`, `schema.yml`, `tests/`); граф — `docs/lab07/dbt_graph.png`.

dbt вимагає Python 3.11, тому для нього окреме середовище `.venv-dbt` (створюється через uv, у Git не потрапляє). Профіль `dbt/profiles.yml` — копія `profiles.yml.example`, читає `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`.
```fish
docker compose up -d
uv venv --python 3.11 .venv-dbt
uv pip install --python .venv-dbt/bin/python -r lab07/requirements.txt   # dbt-core 1.10.13, dbt-postgres 1.10.0
cp dbt/profiles.yml.example dbt/profiles.yml
set -x PGHOST localhost; set -x PGPORT 5432; set -x PGDATABASE cityflow_s08; set -x PGUSER cityflow_user
set -x PGPASSWORD (string replace "POSTGRES_PASSWORD=" "" (grep "^POSTGRES_PASSWORD=" .env))
.venv-dbt/bin/dbt debug --project-dir dbt --profiles-dir dbt
.venv-dbt/bin/dbt build --project-dir dbt --profiles-dir dbt                # 8 моделей, 38 тестів даних, 3 unit tests: PASS=49
.venv-dbt/bin/dbt docs generate --project-dir dbt --profiles-dir dbt
uv run python scripts/lab07/build_graph.py                                  # docs/lab07/dbt_graph.png з manifest.json
psql -X -v ON_ERROR_STOP=1 -f sql/lab07/01_staging_check.sql                # джерела = staging
psql -X -v ON_ERROR_STOP=1 -f sql/lab07/02_monthly_reconciliation.sql       # місяць × валюта: джерело = вітрина = ЛР3
psql -X -v ON_ERROR_STOP=1 -f sql/lab07/03_independent_metrics.sql
psql -X -v ON_ERROR_STOP=1 -f sql/lab07/04_examples.sql
```
Дослід 3 → 5 → 5 (змінює лише `lab07_check*`):
```fish
psql -X -v ON_ERROR_STOP=1 -f lab07/07_sandbox_setup.sql
.venv-dbt/bin/dbt run --project-dir dbt --profiles-dir dbt --target check --select +int_orders --full-refresh
psql -X -v ON_ERROR_STOP=1 -f lab07/07_check_increment.sql                  # 3/3, дві порожні вибірки
psql -X -v ON_ERROR_STOP=1 -f lab07/07_apply_increment.sql
.venv-dbt/bin/dbt run --project-dir dbt --profiles-dir dbt --target check --select +int_orders
psql -X -v ON_ERROR_STOP=1 -f lab07/07_check_increment.sql                  # 5/5 (повторити три команди ще раз — знову 5/5)
.venv-dbt/bin/dbt run --project-dir dbt --profiles-dir dbt --target check --select +int_orders --full-refresh
psql -X -v ON_ERROR_STOP=1 -f lab07/07_check_increment.sql                  # 5/5 після повної перебудови
```
Негативний тест валюти (`ZZZ` → FAIL → відновлення → PASS) — команди з розділу 4 `lab07/results_template.md`. `dbt test` повертає код 1 при FAIL; кількість рядків-порушень видно у виводі (`Got 1 result`). Числа й пояснення — `docs/lab07/results.md`, виводи — `docs/lab07/output/`.

## Висновки та обмеження
1. Ключі й grain чотирьох файлів підтверджено; повторення ключів — лише повні дублікати.
2. Проблеми джерел (відсутні батьки, `UA H`, не-ISO дати, нульова ціна активного товару, пробіли) не виправляються вручну, а обробляються явними правилами з обліком.
3. Core публікується атомарно; повторний запуск не змінює бізнес-стан, збій відкочується, `FAILED` зберігається в журналі.
4. Суми `orders` і `order_items` рахуються й звіряються окремо за валютою; прямий JOIN завищує суми.
5. Обмеження: лише повний snapshot (без UPSERT/SCD); `payments`, `refunds`, `couriers`, `deliveries`, `service_zones` не завантажуються; швидкодія не вимірювалась.

Використання ШІ описано в `AI_USAGE.md`.
