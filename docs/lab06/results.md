# Лабораторна №6 — результати

Студент / варіант: Полянський Тимотей, ФЕП-34 / `S08`  
Гілка / commit: `lab/06-warehouse` (від `lab/05-data-quality`), код запусків — `120650f`, перевірки — `8e8e4c7`; [PR #6](https://github.com/TimoteyPolyanskiy/data-engineering-cityflow-S08/pull/6)  
Версії Python і PostgreSQL: Python 3.14.8 (uv), psycopg 3.3.6, pytest 9.1.1; PostgreSQL 16.15 (`postgres:16-alpine`)  
Навчальна БД (без пароля): `cityflow_s08` у Docker (`docker-compose.yml`), `DATABASE_URL` — з `.env.lab04` (поза Git)

## 1. Модель

ERD: `erd.png`. Опис: `model.md`.

| Таблиця | Що представляє один рядок | Ключ |
|---|---|---|
| dim_customer | одна версія клієнта (SCD2 за містом), інтервал `[valid_from, valid_to)` | `customer_key` (identity); BK `customer_id` |
| dim_merchant | один заклад | `merchant_key` (identity); BK `merchant_id` |
| dim_product | один товар у поточному описі (SCD1) | `product_key` (identity); BK `product_id` |
| dim_date | одна календарна дата | `date_key` (date) |
| fact_orders | одне прийняте замовлення | `order_id` |
| fact_order_items | одна прийнята позиція | `order_item_id` |

Початкова версія `valid_from = '-infinity'`: атрибути snapshot `core.customers` прийнято чинними для всієї попередньої історії — навчальне припущення, не відновлена історія. Дата замовлення — `(created_at AT TIME ZONE 'Europe/Kyiv')::date`; `dim_date`: 373 дати, 2025-09-01 … 2026-09-08.

## 2. Звірка початкового завантаження

| Перевірка | Джерело | DWH | Різниця / висновок |
|---|---|---|---|
| Кількість замовлень | 6416 | 6416 | 0 |
| Кількість позицій | 14027 | 14027 | 0 |
| Ключі замовлень: обидва напрями EXCEPT ALL | validated − dwh: 0 | dwh − validated: 0 | набори однакові |
| Ключі позицій: обидва напрями EXCEPT ALL | validated − dwh: 0 | dwh − validated: 0 | набори однакові |

| Валюта | SUM(total_amount) у validated.orders | У dwh.fact_orders | Різниця |
|---|---|---|---|
| EUR | 359.02 | 359.02 | 0.00 |
| UAH | 3 876 401.31 | 3 876 401.31 | 0.00 |
| USD | 610.05 | 610.05 | 0.00 |

| Валюта | SUM(line_total) у validated.order_items | У dwh.fact_order_items | Різниця |
|---|---|---|---|
| EUR | 305.42 | 305.42 | 0.00 |
| UAH | 3 179 134.01 | 3 179 134.01 | 0.00 |
| USD | 511.46 | 511.46 | 0.00 |

Це дві окремі звірки; суму заголовків не прирівнюють до суми позицій. Таблиця — `reconciliation.csv`, вивід — `output/07_reconciliation.txt`. Замовлень без позицій — 422 (420 зі зрізу ЛР4 + 2 з core), вони лишаються у `fact_orders`.

## 3. Type 1: товар

Власний product_id: `S08-P000011`; product_key до / після: 11 / 11

| Поле | До | Після delta | Після повтору |
|---|---|---|---|
| unit_price_uah | 235.46 | 268.10 | 268.10 |
| is_active | true | true | true |
| source_version_at | -infinity | 2026-09-23 08:00:00+00 | 2026-09-23 08:00:00+00 |

Перевірка незмінності історичних unit_price / line_total у фактах: 97 позицій `S08-P000011`, `SUM(line_total)` = 27 386.46 UAH до й після delta; md5 усіх рядків `fact_order_items` однаковий (`daf1b443…`).
Невідомі product_id та прийняте рішення: 0 з 30 (усі є в `dim_product`); unmatched-рядки не створювали б товарів, а потрапили б у список `unmatched_ids` звіту запуску.

## 4. Type 2: клієнт

Власний customer_id зі зміненим містом: `S08-C000515` (Kyiv → Dnipro, `updated_at` 2026-09-24T10:00:00Z)

| customer_key | city | valid_from | valid_to | is_current |
|---|---|---|---|---|
| 8 | Kyiv | -infinity | 2026-09-24 10:00:00+00 | false |
| 804 | Dnipro | 2026-09-24 10:00:00+00 | NULL | true |

| Момент SELECT із VALUES | Очікувана версія | Фактично | Пояснення |
|---|---|---|---|
| updated_at − 1 мікросекунда | Стара | Kyiv (стара) | `ts < valid_to` старої |
| updated_at | Нова | Dnipro (нова) | `ts >= valid_from` нової, інтервал піввідкритий |
| Пізніше updated_at | Нова | Dnipro (нова) | поточна версія |

Невідомі ID або невпорядковані зміни: 0. Із 18 рядків delta 6 — справжні зміни міста (нові версії), 12 — те саме місто (версій не створено). Фактів після зміни немає: останнє замовлення — 2026-09-07, зміни — з 2026-09-22.

## 5. Повторний запуск

| Стан | Кількість фактів | Суми за валютами | Версії клієнтів | Відповідність ключів / warehouse_modified_at |
|---|---|---|---|---|
| Після початкового завантаження | 6416 / 14027 | як у розділі 2 | 800 | md5 ключів клієнтів `f0567ec9…`, товарів `3d50f50e…`, закладів `75c282ab…`; усі 6416 фактів — `02:56:28.677412+00` |
| Після delta | 6416 / 14027 | ті самі | 806 | клієнти `9452adad…` (+6 версій), товари й заклади — ті самі; md5 фактів `462dc65b…` / `daf1b443…` — ті самі; `warehouse_modified_at` — те саме |
| Після повтору тієї самої delta | 6416 / 14027 | ті самі | 806 | вивід `01_state.sql` побайтово збігається зі станом після delta |
| Після повтору початкового завантаження | 6416 / 14027 | ті самі | 806 | вивід побайтово збігається; атрибути товарів (`539db309…`) не повернулись до значень core |

Незмінні факти, на яких перевірено warehouse_modified_at: усі 6416 `fact_orders` мають одне значення з першої публікації (02:56:28.677412+00) після трьох наступних запусків; md5 усіх колонок `fact_orders` (разом з `warehouse_modified_at`) не змінився. Справді змінених фактів не було: delta не змінила версію клієнта для жодного наявного замовлення.

## 6. Тести та SQL-перевірки

| Перевірка 06_check_scd.sql | Кількість повернутих рядків | Висновок |
|---|---|---|
| Одна поточна версія на клієнта | 0 | виконано |
| Немає перетину інтервалів | 0 | виконано |
| Fact order належить часовому інтервалу своєї версії | 0 | виконано |

Власні тести й фактичний вивід: `pytest -v tests/lab06` — 13 passed (`output/01_tests.txt`): нова версія при зміні міста, без версії при тому самому місті, повтор, конфлікт під тією самою версією, невідомий ID і раніша зміна, порядок за `updated_at`, `NULL` для невідомого міста, час без offset; Type 1 — новіша версія, повтор, застаріла версія, unmatched, конфлікт; розбір файлів S08. Зупинки (`scripts/lab06/check_stops.py`, у транзакції, що відкочується): зникле замовлення → `ORDER_DISAPPEARED`, клієнт без версії → `DIMENSION_KEY_NOT_FOUND`; стан `dwh` і `validated` після цього не змінився (`output/09_*.txt`).
Помилки, які було знайдено та виправлено: перший приклад Type 1 (`S08-P000087`) не мав жодного продажу, тож не доводив незмінність історичних сум — додано `S08-P000011` з 97 позиціями.

## 7. Відтворення

Точна послідовність команд без секретів — `README.md`, розділ «Лаба 6». Коротко (fish, з кореня репозиторію):
```fish
set -x DATABASE_URL (string replace "DATABASE_URL=" "" (grep "^DATABASE_URL=" .env.lab04))
uv run python lab06/run_sql.py lab06/06_schema.sql
uv run python lab06/run_sql.py sql/lab06/00_input_tables.sql
uv run python -m pytest -q tests/lab06
uv run python -m pipeline warehouse --student S08
uv run python -m pipeline warehouse --student S08 --changes lab06/changes/S08
uv run python -m pipeline warehouse --student S08 --changes lab06/changes/S08
uv run python -m pipeline warehouse --student S08
uv run python lab06/run_sql.py lab06/06_check_scd.sql
```
Файли даних свого варіанта: `lab06/changes/S08/`.

## 8. AI BLACK BOX

Див. `AI_USAGE.md`, розділ «Лабораторна робота №6», і розділ «Використання ШІ» в PDF.

## 9. Висновок

Доведено: факти повністю відповідають `validated` за ключами (EXCEPT ALL в обидва боки) і сумами окремо за валютами; Type 1 оновлює опис товару без зміни історичних продажів; Type 2 створює нову версію лише при справжній зміні міста з правильною піввідкритою межею; повтор delta і baseline не змінює ні ключів, ні фактів, ні `warehouse_modified_at`. Припущення: початкова історія міста (`-infinity`) не відновлена, а прийнята; фактів після змін міста в наборі немає. У ЛР7 передаються `dwh.fact_orders` (з `warehouse_modified_at`) і виміри.
