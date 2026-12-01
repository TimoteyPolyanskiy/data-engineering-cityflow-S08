# Лабораторна №5 — результати

ПІБ / група / student_id: Полянський Тимотей / ФЕП-34 / `S08`  
Гілка / commit / Pull Request: `lab/05-data-quality` (від `lab/04-ingestion`) / код запусків — `63d62f9` / [PR #5](https://github.com/TimoteyPolyanskiy/data-engineering-cityflow-S08/pull/5)  
Версії Python / PostgreSQL / залежностей: Python 3.14.8 (uv 0.13.4), PostgreSQL 16.15 (`postgres:16-alpine`), psycopg 3.3.6, pytest 9.1.1 (у `lab05/requirements.txt` — psycopg 3.2.10; використано версію з `uv.lock` попередніх лаб)  
Каталог робочого експорту / contract_version / reference_time: `runtime/source_01` і `runtime/source_02` (поза Git) / `cityflow_v1` / `2026-09-08T08:00:00Z`  
Команди запуску (без паролів): див. README, розділ «Лаба 5». `DATABASE_URL` задається в терміналі з `.env.lab04`.

Джерело зрізу ЛР4: мій комплект ЛР4 зберіг дані в `stg.lab04_records` (420 замовлень, 4064 події того самого `batch_01_normal`), а не в `lab04_stg.orders` / `lab04_stg.delivery_events` (8 / 24). Тому `sql/lab05/00_lab04_stg_views.sql` створює два read-only представлення з потрібними назвами; `export_sources.py` використано без змін.

## 1. Контрольні тести — лише події з test_data/S08

| Сценарій | Очікування | Фактично | Доказ |
|---|---|---|---|
| normal | 24 accepted / 0 rejected / 0 duplicate | 24 / 0 / 0, PASS | `output/04_fixture_normal.txt`, тест `test_normal_fixture_accepts_all_24_events` |
| mixed | 23 accepted / 6 rejected / 1 duplicate | 23 / 6 / 1; причини: MISSING_ID, EVENT_TYPE_NOT_ALLOWED, ORDER_NOT_FOUND, INVALID_TIMESTAMP, KEY_CONFLICT ×2 | `output/04_fixture_mixed.txt`, `output/16_quarantine_examples.txt` |
| incomplete | BLOCKED; публікації немає | BLOCKED, `EXPORT_COUNT_MISMATCH:events:23!=24`, код виходу 2 | `output/04_fixture_incomplete.txt` |
| Зміна порядку mixed | Ті самі кількості та accepted event_id | 5 випадкових перестановок і зворотний порядок — ті самі 23/6/1 і той самий набір accepted | `test_mixed_fixture_order_does_not_change_the_result`, `test_reversed_mixed_fixture_keeps_counts` |

Усього `pytest -v tests/lab05` — 25 passed (`output/03_tests.txt`), без БД.

## 2. Робочий CityFlow — ваші фактичні кількості

| Сутність | input | accepted | rejected | duplicate | Чи збігається баланс? |
|---|---:|---:|---:|---:|---|
| orders (core 5996 + ЛР4 420) | 6416 | 6416 | 0 | 0 | так |
| items (core) | 14027 | 14027 | 0 | 0 | так |
| events (ЛР4) | 4064 | 2208 | 1856 | 0 | так |

Для кожної сутності: `input = accepted + rejected + duplicate`; input взято з manifest (`output/15_check_final.txt`, розділ 2).
Попередження не є четвертим класом рядків.

Причини відхилення подій (1856 рядків, 1867 порушень): `PAYLOAD_VERSION_NOT_SUPPORTED` — 1164; `ORDER_NOT_FOUND` — 656; `EVENT_TYPE_NOT_ALLOWED` — 17; `EVENT_TYPE_NOT_ALLOWED + ORDER_NOT_FOUND` — 11; `PAYLOAD_VERSION_NOT_SUPPORTED + EVENT_TYPE_NOT_ALLOWED` — 8. Правила: Q08 — 1200 рядків (1172 версії 2, 36 типу `cancelled`), Q07 — 667. Q09 (WARN): 1 замовлення `S08-O0001712` (total 712.05, розрахунок 574.88), суму не змінено.

## 3. Публікація та відновлення

| Сценарій | run_id / статус | Стан validated до / після | Доказ |
|---|---|---|---|
| Основний запуск | `39ba81dd-33a2-4406-bc10-de91762e5cfc` / WARN | 0/0/0 → 6416 / 14027 / 2208 | `output/05_validated_before.txt`, `06_run_1.txt`, `07_check_after_run_1.txt` |
| Повтор того самого експорту | `533552e6-89af-411a-9f9a-f95e5e918469` / WARN | ті самі md5 трьох таблиць, змінився лише `quality_run_id` | `08_*.txt` |
| Новий експорт `source_02` | `9ee50afb-ba49-4729-9440-df213bb61758` / WARN | ті самі md5; SHA-256 усіх 7 файлів збігаються з `source_01` | `09_export_source_02.txt`, `10_*.txt` |
| Неповний export (без `events.json`) | `b82f48fc-9431-41aa-b615-611258a5c98d` / BLOCKED, `EXPORT_FILE_MISSING:events.json`, код 2 | без змін, `quality_run_id` = `9ee50afb…` | `11_*.txt` |
| Збій перед COMMIT | `e468bcb8-2049-4d25-b2d1-af1ea42408a3` / FAILED, `INJECTED_BEFORE_COMMIT`, код 1 | без змін; рішень і quarantine цього run — 0 | `12_*.txt`, `15_check_final.txt` |
| Повтор після збою | `251a8486-50b3-400e-b37b-30dd661ef317` / WARN | ті самі md5, `quality_run_id` = `251a8486…` | `13_*.txt` |

md5 бізнес-полів validated (без `quality_run_id`): orders `c8bc751f8357bd06e8b325904ca84321`, order_items `5e9c14db127147c9e6aecb2d0872d89b`, delivery_events `3abbfe2e1d8eb4281587187078aa1ffb`.
Перший BLOCKED-запуск неповного експорту (`125b7869…`) зроблено до того, як CLI почав друкувати причину блокування; результат той самий.

Приклад quarantine (робочий run, `events`, рядок 1300): `reason_codes = ["PAYLOAD_VERSION_NOT_SUPPORTED"]`, payload `{"event_id": "S08-EVT000051584", "order_id": "S08-O0006161", "event_type": "merchant_accepted", "payload_version": 2, …}`. Повний payload — `quarantine.records`; інші приклади — `output/16_quarantine_examples.txt`.

Звірка сум accepted orders і validated.orders (`total_amount`, окремо за валютою): EUR 359.02 = 359.02 (33 замовлення), UAH 3 876 401.31 = 3 876 401.31 (6340), USD 610.05 = 610.05 (43). Це суми замовлень, не дохід платформи.

Q10 (суха перевірка `--dry-run`, `source_02`): `max(available_at)` = `2026-09-07T23:39:12Z`. Для `2026-09-08T08:00:00Z` — відставання 8.35 год, Q10 не спрацьовує; для `2026-10-15T08:00:00Z` — 896.35 год > 10 днів, Q10 = WARN (`output/14_q10_dry_run_*.txt`). Час подій не змінювався.

## 4. Висновок

Реалізовано контракт `cityflow_v1` з правилами Q01–Q10, класифікацію кожного вхідного рядка, журнал `quality.*`, quarantine з первинним payload і транзакційну заміну трьох таблиць `validated`. Виявлено реальні проблеми зрізу ЛР4: 1172 події мають `payload_version = 2`, 36 — тип `cancelled`, якого немає в переліку, 667 посилаються на замовлення, яких немає ні в core, ні в зрізі ЛР4. Перевірки не доводять, що суми замовлень правильні по суті (Q09 лише попереджає), що джерело передало всі події, і не виправляють відхилені записи — наступні роботи читають лише `validated`.

## 5. AI BLACK BOX

Див. `AI_USAGE.md`, розділ «Лабораторна робота №5», і розділ «Використання ШІ» в PDF.
