# Лабораторна робота 7 · Результати

Студент, варіант SXX, гілка й commit: Полянський Тимотей, ФЕП-34, `S08`; гілка `lab/07-dbt` (від `lab/06-warehouse`); моделі й тести — `ab65411`, `dc4968c`, виводи — `0f629e9`  
Версії Python, PostgreSQL, dbt Core та dbt-postgres: Python 3.11.17 (окреме середовище `.venv-dbt`, створене `uv venv --python 3.11`), PostgreSQL 16.15 у Docker (`postgres:16-alpine`, БД `cityflow_s08`), клієнт `psql` 18.6, dbt Core 1.10.13, dbt-postgres 1.10.0 (`output/00_versions.txt`)

Робочі звірки виконано в `dev` (схема `analytics`), експеримент із трьома рядками — у `check` (`lab07_check` → `lab07_check_result`). Усі виводи — `docs/lab07/output/`.

## 1. Джерела та моделі

| Джерело | Рядків у джерелі | Рядків у staging | Розбіжності ключів |
|---|---:|---:|---:|
| dwh.fact_orders | 6416 | 6416 (`stg_orders`) | 0 |
| dwh.fact_order_items | 14027 | 14027 (`stg_items`) | 0 |
| validated.delivery_events | 2208 | 2208 (`stg_events`) | 0 |

Розбіжності — сума `EXCEPT ALL` ключів в обидва боки (`sql/lab07/01_staging_check.sql`, вивід `output/51_01_staging_check.txt`).

Що означає один рядок у кожній з трьох проміжних моделей?
- `int_orders` (incremental, 6416 рядків) — одне замовлення (`order_id`) з усіма полями факту ЛР6, усі статуси.
- `int_items_by_order` (view, 5994 рядки) — одне замовлення, що має хоча б одну прийняту позицію: `known_units = SUM(quantity)`, `item_count = COUNT(*)`.
- `int_delivery_times` (view, 392 рядки) — одна доставка (`delivery_id`): її замовлення, `picked_up_at`, `delivered_at`, `duration_minutes`, `has_valid_duration`.

Вітрини: `analytics.mart_orders_daily` — 4161 рядок, `analytics.mart_delivery_daily` — 199 рядків.

Граф від джерел до двох вітрин: `docs/lab07/dbt_graph.png` (побудовано скриптом `scripts/lab07/build_graph.py` з `dbt/target/manifest.json` після `dbt docs generate`).

## 2. Чи можна довіряти денним показникам

У моїх даних випадку «A + B в одній групі» немає: 179 денних груп мають замовлення без позицій, але в жодній із них немає одночасно замовлення з позиціями (`output/54_04_examples.txt`: `groups_with_itemless = 179`, `mixed_groups = 0`). Усього доставлених замовлень без позицій — 326 (вони лишаються у вітрині з `known_units = 0`). Приклад із даних: 2025-11-10, заклад 6 «Well Care 06», UAH — одне замовлення `S08-O0001142` на 208.14 без позицій → `order_count = 1`, `order_amount = 208.14`, `known_units = 0`, `orders_without_items = 1`.

Тому правило перевірено на власному невеликому прикладі — unit test dbt `ut_orders_daily_order_without_items`, який виконує саме SQL `mart_orders_daily` на вхідних рядках: A (100 грн, позиції 2 + 1), B (80 грн, без позицій), C (999 грн, `cancelled`, має бути відкинуте). Очікуваний і фактичний рядок: `order_count = 2`, `order_amount = 180.00`, `avg_order_amount = 90.00`, `known_units = 3`, `orders_without_items = 1` — PASS (`output/40_dbt_build_dev.txt`).

Звірка `dwh.fact_orders` (delivered) з `analytics.mart_orders_daily` за межами місяця Europe/Kyiv і валютою — 37 пар місяць × валюта, у всіх різниця 0 замовлень і 0.00 (`sql/lab07/02_monthly_reconciliation.sql`, `output/52_02_monthly_reconciliation.txt`). Фрагмент і підсумок:

| Місяць / валюта | Джерело: замовлень / сума | Вітрина: замовлень / сума | Різниця | Звірка з ЛР3 |
|---|---|---|---|---|
| 2025-09 / EUR | 3 / 22.13 | 3 / 22.13 | 0 / 0.00 | 3 / 22.13 — збігається |
| 2025-09 / UAH | 342 / 194 770.44 | 342 / 194 770.44 | 0 / 0.00 | 342 / 194 770.44 — збігається |
| 2025-10 / UAH | 416 / 263 794.62 | 416 / 263 794.62 | 0 / 0.00 | поза періодом ЛР3 |
| 2026-09 / USD | 2 / 27.69 | 2 / 27.69 | 0 / 0.00 | поза періодом ЛР3 |
| Усі місяці / EUR | 30 / 336.94 | 30 / 336.94 | 0 / 0.00 | — |
| Усі місяці / UAH | 5224 / 3 200 899.47 | 5224 / 3 200 899.47 | 0 / 0.00 | — |
| Усі місяці / USD | 33 / 477.30 | 33 / 477.30 | 0 / 0.00 | — |

Звірка з ЛР3. Мій запит ЛР3 (`lab03_cf.v_daily_orders`) працював на `core.orders` і фіксованому періоді 2025-09 (`lab03_cf.settings`), а ЛР7 — на `dwh.fact_orders` (core + зріз ЛР4). Тому порівняно той самий місяць за тими самими межами Europe/Kyiv і ключами: доставлені `order_id` за 2025-09 у ЛР3 і в `dwh` однакові (`EXCEPT ALL` в обидва боки — 0 / 0); суми за валютами однакові, одиниці теж (EUR 8, UAH 916); з 284 денних рядків ЛР3 усі 284 мають ті самі `order_count`, `order_amount`, `avg_order_amount`, одиниці й `orders_without_items` у вітрині (зіставлення `merchant_id → merchant_key` через `dwh.dim_merchant`). Період ЛР3 не змінювався.

| Показник | З незалежного запиту до джерела | Із вітрини | Різниця |
|---|---:|---:|---:|
| known_units доставлених замовлень | 14329 | 14329 | 0 |
| Доставлені замовлення без позицій | 326 | 326 | 0 |
| Усі delivery_id | 392 | 392 | 0 |
| Доставки з двома придатними часами | 184 | 184 | 0 |
| Доставки з відсутньою або непридатною парою часу | 208 | 208 | 0 |
| Сума виміряних хвилин | 7776.00 | 7776.00 | 0 |

Чому 208 без пари: 152 доставки не мають `courier_picked_up`, 149 — `delivered`, 93 — жодного з двох; завершення раніше початку — 0 (`output/53_03_independent_metrics.txt`). Кожен `delivery_id` належить одному `order_id`, кожна доставка має замовлення в `int_orders`.

Закінчена доставка з двома позначками: `S08-D0006001` (замовлення `S08-O0006001`): `picked_up_at` 2026-09-01 11:05:00+00, `delivered_at` 11:24:00+00 → `duration_minutes` = 19. Невиміряна: `S08-D0006169` — є лише `delivered_at` 2026-09-04 13:52:18+00, `picked_up_at` відсутній → `duration_minutes = NULL`, `has_valid_duration = false`. Рядок вітрини з обома випадками: 2026-09-01, «Craft Point 02», UAH — `delivery_count = 3`, `measured_count = 2`, `missing_duration_count = 1`, `total_duration_minutes = 80`, `avg_duration_minutes = 40`. Загалом середня виміряна тривалість 7776.00 / 184 = 42.26 хв.

Яким буде середнє, якщо жодної тривалості виміряти не можна? `NULL` («невідомо»), а `total_duration_minutes = 0`. У вітрині таких рядків 83, і в усіх 83 `avg_duration_minutes IS NULL` при `total_duration_minutes = 0`. Те саме правило й обернений порядок часу перевірено unit tests `ut_delivery_daily_one_missing_time` (приклад методички: 2 доставки, 20 хв → 2 / 1 / 1 / 20 / 20) і `ut_delivery_times_invalid_pairs` (лише `delivered` або `delivered` раніше `courier_picked_up` → NULL, не 0).

## 3. Чи збігаються інкремент і повна перебудова

Порядок команд — як у `lab07/README.md`. Відбиток — md5 усіх рядків `lab07_check_result.int_orders`, відсортованих за `order_id`.

| Стан | Джерело / модель (рядки) | Відмінні рядки | Дублікати order_id |
|---|---|---:|---:|
| Початкова копія (`--full-refresh`, `SELECT 3`) | 3 / 3 | 0 | 0 |
| Після зміни та двох вставок (incremental, `INSERT 0 5`) | 5 / 5 | 0 | 0 |
| Після повторної зміни й запуску (`UPDATE 1`, `INSERT 0 0`; incremental `INSERT 0 3`) | 5 / 5 | 0 | 0 |
| Після повної перебудови (`--full-refresh`, `SELECT 5`) | 5 / 5 | 0 | 0 |

md5: початковий стан `bc1fdac7…`; після інкременту, після повтору й після повної перебудови — той самий `2920b9004542f32e876e0bab3bc7919d`, тобто склад рядків після incremental і full-refresh однаковий. Виводи: `output/10_…` – `22_…`.

Виправлене замовлення: `S08-O0000001`, UAH, `total_amount` 263.11 → 268.11 (`subtotal_amount` 196.55 → 201.55), `warehouse_modified_at` 2026-09-08 08:00:00+00 → 2026-10-01 10:00:00+00. Ключ не повторився: `delete+insert` замінив старий рядок.

Запізнілий запис: `S08-O0000001__LAB07_LATE`, `created_at` 2025-08-31 11:47:50+00 (на день раніше за найстаріше замовлення копії), `warehouse_modified_at` 2026-10-01 10:00:00+00. Новий: `S08-O0000001__LAB07_NEW`, `created_at` 2025-09-02 11:47:50+00.

Чому його знайдено? Фільтр інкременту дивиться не на `created_at`, а на `warehouse_modified_at`: 2026-10-01 10:00 ≥ watermark 2026-09-08 08:00, тому стара дата створення не заважає. Через `≥` другий запуск знову взяв 3 рядки з часом, що дорівнює watermark (`INSERT 0 3`), і замінив їх тими самими значеннями — повтор не змінив результату.

За якого порядку публікації watermark перестане бути надійним? Коли зміна з'являється в джерелі пізніше, ніж модель уже прочитала більший час, але з `warehouse_modified_at` нижче watermark (час поставлено «заднім числом» або довга транзакція зафіксувала ранній час і завершилась після наступного запуску), а також коли запис фізично видаляють. Перевірено на копії (`output/31_…` – `36_…`): при watermark 2026-10-01 10:00 змінено `S08-O0000002` (+1.00) з часом 2026-09-30 00:00 → інкремент зміну пропустив (`source_only` 1318.46 і `target_only` 1317.46), `--full-refresh` виправив (0 відмінностей). Після цього копію повернуто до стану 5/5 (md5 `2920b900…`). Для таких випадків і для зміни бізнес-логіки моделі потрібна повна перебудова (`--full-refresh`) або окрема політика обліку змін (журнал видалень, час фіксації, що не йде назад).

Окреме спостереження в `dev`: у ЛР6 усі 6416 фактів опубліковано однією транзакцією з одним `warehouse_modified_at` (2026-12-01 02:56:28.677412+00), тому кожен інкрементальний `dbt build` у dev через `≥` перечитує всі 6416 рядків (`INSERT 0 6416`). Результат правильний, але виграшу в обсязі немає, доки нові зміни не отримають новіший час.

## 4. Чи виявляють тести помилку

`dbt/models/schema.yml`: `not_null` + `unique` для `int_orders.order_id`, `accepted_values` `valid_int_orders_currency` (UAH, EUR, USD), `relationships` для `customer_key`, `merchant_key`, `date_key` (`int_orders`) і `product_key` (`stg_items`) до вимірів `dwh`, а також `stg_items.order_id` і `int_delivery_times.order_id` до `int_orders`; `unique` для ключів staging і проміжних моделей; `not_null` для ключів вітрин; описи зерна, колонок, одиниць, формул і часової зони. Власні SQL-тести (`dbt/tests/`):

| Тест | Умова успіху |
|---|---|
| `assert_mart_orders_daily_grain_unique`, `assert_mart_delivery_daily_grain_unique` | немає трійки `report_date × merchant_key × currency` з `COUNT(*) > 1` |
| `assert_monthly_orders_match_source` | місячні `order_count` / `order_amount` вітрини = delivered у `fact_orders` за тими самими межами Europe/Kyiv і валютами |
| `assert_items_not_multiplied` | за валютами кількість замовлень і `known_units` вітрини = незалежний підрахунок по позиціях відібраних замовлень |
| `assert_delivery_single_order` | кожен `delivery_id` має один `order_id` |
| `assert_delivery_counts_balance` | `measured + missing = delivery_count` у кожному рядку; сума `delivery_count` = кількість `delivery_id` |
| `assert_int_orders_matches_source` | `int_orders` = джерело за всіма полями (`EXCEPT ALL` в обидва боки), у `dev` і в `check` |

Фактичний вивід FAIL → PASS: після `UPDATE … currency='ZZZ'` (`UPDATE 1`) і `dbt run --target check --select +int_orders --full-refresh` тест дав `1 of 1 FAIL 1 valid_int_orders_currency … Got 1 result, configured to fail if != 0`, код 1; порушення — `S08-O0000001 | ZZZ` (`output/25_test_currency_FAIL.txt`, `26_broken_row.txt`). Після відновлення з `lab07_check.baseline` (`UPDATE 1`) і повної перебудови — `1 of 1 PASS valid_int_orders_currency`, `Done. PASS=1`; `07_check_increment.sql` — 5 / 5, відмінностей і дублікатів немає (`output/29_…`, `30_…`).

Короткий результат повного `dbt build` у dev: `Finished running 1 incremental model, 2 table models, 38 data tests, 3 unit tests, 5 view models` → `Done. PASS=49 WARN=0 ERROR=0 SKIP=0 NO-OP=0 TOTAL=49` (`output/40_dbt_build_dev.txt`). Перший запуск збірки впав на двох unit tests: очікувані значення були записані як `180`, `90`, `20`, а `numeric` PostgreSQL повертає `180.00`, `90.00`, `20.0000000000000000`; логіку не змінювано, виправлено формат очікуваних значень.

Де збережено власні SQL-тести, звірки та граф: тести — `dbt/tests/`, unit tests і опис моделей — `dbt/models/schema.yml`; звірки — `sql/lab07/01_staging_check.sql` … `04_examples.sql`; граф — `docs/lab07/dbt_graph.png` (`.dot` поруч). Після всіх команд ЛР7 стан `dwh` (вивід `sql/lab06/01_state.sql` з md5 фактів і ключів) побайтово збігається зі станом після ЛР6 (`output/60_dwh_state_after_lab07.txt` = `docs/lab06/output/09_state_after_stops.txt`).

## 5. Відтворення й AI BLACK BOX

Точні команди збірки, тестів та створення документації (fish, з кореня репозиторію; пароль не друкується):

```fish
docker compose up -d
uv venv --python 3.11 .venv-dbt
uv pip install --python .venv-dbt/bin/python -r lab07/requirements.txt
cp dbt/profiles.yml.example dbt/profiles.yml
set -x PGHOST localhost; set -x PGPORT 5432; set -x PGDATABASE cityflow_s08; set -x PGUSER cityflow_user
set -x PGPASSWORD (string replace "POSTGRES_PASSWORD=" "" (grep "^POSTGRES_PASSWORD=" .env))
.venv-dbt/bin/dbt debug --project-dir dbt --profiles-dir dbt
.venv-dbt/bin/dbt build --project-dir dbt --profiles-dir dbt
.venv-dbt/bin/dbt docs generate --project-dir dbt --profiles-dir dbt
uv run python scripts/lab07/build_graph.py
psql -X -v ON_ERROR_STOP=1 -f sql/lab07/02_monthly_reconciliation.sql
```

Експеримент 3 → 5 → 5 і негативний тест — команди з `lab07/README.md` і розділу 4 шаблону без змін (з `.venv-dbt/bin/dbt` замість `dbt`).

AI BLACK BOX (той самий текст, що в `AI_USAGE.md`): Інструмент: Claude. Поставлені завдання: за правилами методички підготувати чернетки восьми моделей dbt, тестів і SQL-звірок; заповнити `results.md` числами з власних запусків. Внесок автора: постановка завдань, перевірка результатів запусків і пояснення коду. Перевірка `unique_key` і фільтра змін на копії `lab07_check`: після інкременту, повтору й повної перебудови — 5/5, нуль відмінностей і однаковий md5; зміну з часом нижче watermark інкремент пропустив, а `--full-refresh` виправив. Формулу вітрини звірено з незалежним запитом до `dwh` (37 пар місяць × валюта, різниця 0) і з ЛР3 (284 з 284 денних рядків). Виправлені помилки: перші unit tests очікували `180` і `20`, а PostgreSQL повертає `180.00` і `20.0000000000000000` — змінено очікування, не логіку; приклад невиміряної доставки без жодного часу замінено доставкою лише з `delivered`, як у методичці.

Що саме передаєте до ЛР8: робочу папку `dbt/` у корені (моделі, `sources.yml`, `schema.yml`, тести, `profiles.yml.example`), дві повні вітрини `analytics.mart_orders_daily` (4161 рядок) і `analytics.mart_delivery_daily` (199 рядків), схеми `dwh`, `validated`, `analytics`, версії з `requirements.txt` і команди з цього розділу.
