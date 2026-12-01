#import "template.typ": *

#show: report.with(
  lab-number: "5",
  discipline: "Методи та технології інженерії даних",
  topic: "Автоматизований контроль якості даних",
  course: "3",
  group: "ФЕП-34",
  student: "Полянський Тимотей",
  reviewer: "ас. Фостяк Маркіян Романович",
  year: 2026,
  pages: 5,
)

= Мета, середовище та джерела

*Мета:* перетворити перевірки попередніх робіт на відтворюваний етап CityFlow — описати правила в контракті, класифікувати кожен отриманий запис, пояснити причину кожного відхилення, зберегти відхилені записи в quarantine й опублікувати в `validated` лише придатні дані так, щоб неповне джерело чи збій не замінили попередній правильний результат.

#rtable(
  columns: (1.2fr, 3fr),
  [Параметр], [Значення],
  [Студент], [Полянський Тимотей, група ФЕП-34, `student_id: S08`],
  [Середовище], [Python 3.14.8 (uv; `psycopg` 3.3.6, `pytest` 9.1.1), PostgreSQL 16.15 у Docker (`postgres:16-alpine`, БД `cityflow_s08`)],
  [Репозиторій], [#link("https://github.com/TimoteyPolyanskiy/data-engineering-cityflow-S08")[github.com/TimoteyPolyanskiy/data-engineering-cityflow-S08], гілка `lab/05-data-quality` (від `lab/04-ingestion`), Pull Request: #link("https://github.com/TimoteyPolyanskiy/data-engineering-cityflow-S08/pull/5")[pull/5]],
  [Комплект], [`DE_Lab05_materials.zip`, SHA-256 `a2b0fd785079212c…a1b8a5c38`; у репозиторій скопійовано `lab05/` (helpers, `05_schema.sql`, `test_data/S08`) без змін],
  [Власні файли], [`contracts/cityflow_v1.json`, пакет `pipeline/` (`rules.py` — правила без БД, `store.py` — журнал і публікація, `__main__.py` — CLI), `tests/lab05/`, `sql/lab05/`, `docs/lab05/`],
)

*Джерела.* Довідники й основний набір — `core` з ЛР №2 (800 клієнтів, 42 заклади, 531 товар, 5996 замовлень, 14027 позицій). Отримані дані — зріз ЛР №4: мій комплект ЛР4 зберіг його в `stg.lab04_records` (420 замовлень і 4064 події того самого `batch_01_normal`), а не в `lab04_stg.orders` / `lab04_stg.delivery_events`. Тому `sql/lab05/00_lab04_stg_views.sql` створює два read-only представлення з потрібними назвами, і наданий `export_sources.py` працює без змін. Експорт `runtime/source_01` (поза Git) пройшов `inspect_export.py`: 7 файлів, `checksum OK`. SHA-256 у manifest: `core_orders.json` `fd0280558ff9…`, `api_orders.json` `5a787c72e3b0…`, `events.json` `b12a4a88b2af…`. Повторний експорт `source_02` дав побайтово ті самі 7 файлів.

= Контракт і правила

Контракт `contracts/cityflow_v1.json` містить для кожного правила `rule_id`, сутність, умову, рівень і стабільний перелік `reason_codes`, а також дозволені значення (валюти, статуси, 9 типів подій, `payload_version = 1`), поля бізнес-порівняння й пороги (0.01 для Q09, 10 днів для Q10). Код бере ці переліки й поля з контракту.

#dense[
#rtable(
  columns: (0.55fr, 0.95fr, 3.2fr, 2.3fr),
  centered: (0, 1),
  inset: (x: 4pt, y: 3.5pt),
  [ID], [Рівень], [Умова], [reason_codes],
  [Q01], [BLOCK], [7 файлів manifest, SHA-256 і кількості збігаються; для fixture — кількість подій = `expected_event_rows`], [`EXPORT_FILE_MISSING`, `EXPORT_CHECKSUM_MISMATCH`, `EXPORT_COUNT_MISMATCH`],
  [Q02], [REJECT], [ідентифікатори непорожні й є рядками], [`MISSING_ID`, `ID_NOT_STRING`],
  [Q03], [REJECT], [час з offset/Z; гроші — десятковий рядок, не float, до 2 знаків; quantity — ціле > 0], [`INVALID_TIMESTAMP`, `INVALID_MONEY`, `INVALID_QUANTITY`],
  [Q04], [REJECT], [валюта UAH/USD/EUR, суми ≥ 0, статус із переліку], [`INVALID_CURRENCY`, `NEGATIVE_AMOUNT`, `INVALID_STATUS`],
  [Q05], [DUPLICATE], [той самий ключ і ті самі нормалізовані бізнес-поля: перша копія за (`source_name`, `source_row_no`) приймається], [`DUPLICATE_OF_ACCEPTED`],
  [Q06], [REJECT], [той самий ключ, різні бізнес-поля: відхиляється вся група], [`KEY_CONFLICT`],
  [Q07], [REJECT], [orders → core customers/merchants; items → прийняті orders і core products; events → прийняті orders], [`…_NOT_FOUND`, `PARENT_REJECTED`],
  [Q08], [REJECT], [`payload_version = 1`, дозволений `event_type`, є `delivery_id`, `occurred_at`, `available_at`], [`PAYLOAD_VERSION_NOT_SUPPORTED`, `EVENT_TYPE_NOT_ALLOWED`, `MISSING_REQUIRED_FIELD`],
  [Q09], [WARN], [`abs(total − (subtotal + fee − discount)) > 0.01`; суму не змінюємо], [`TOTAL_MISMATCH`],
  [Q10], [WARN], [`reference_time − max(available_at) > 10 днів`], [`STALE_SOURCE`],
)
]

#let st(body, fill: none) = box(stroke: 0.6pt + rgb("#334155"), fill: fill, inset: 5pt, radius: 3pt, width: 100%,
  align(center, { set par(justify: false); text(size: 8.5pt, body) }))
#let ar = align(center + horizon, text(size: 12pt)[→])
#figure(
  block(width: 100%, {
    grid(
      columns: (1fr, 12pt, 1fr, 12pt, 1fr, 12pt, 1fr, 12pt, 1fr),
      align: horizon,
      st[*Експорт*\ 7 JSON + manifest\ (rows, SHA-256)], ar,
      st[*Q01*\ повнота експорту\ ні → BLOCKED], ar,
      st[*Q02–Q04, Q08*\ перевірки одного рядка], ar,
      st[*Q05 / Q06*\ групи за ключем:\ duplicate / conflict], ar,
      st[*Q07*\ посилання на прийнятих батьків],
    )
    v(6pt)
    grid(
      columns: (1fr, 12pt, 1.6fr, 12pt, 1fr),
      align: horizon,
      st[*Рішення* для кожного рядка:\ accepted / rejected / duplicate + `reason_codes`; Q09, Q10 → WARN], ar,
      st(fill: rgb("#f1f5f9"))[*Одна транзакція:* `row_decisions`, `quarantine.records`, `rule_results` → `DELETE` validated (діти → батьки) → `INSERT` orders → items → events → статус PASS/WARN], ar,
      st[*COMMIT* → новий snapshot `validated`\ виняток → ROLLBACK,\ FAILED окремо],
    )
  }),
  kind: image,
  caption: [Потік даних етапу якості (`python -m pipeline quality`)],
)

*Порядок класифікації* (`pipeline/rules.py`, функція `evaluate`): перевірки рядка (Q02–Q04, Q08) → групи за ключем: якщо в групі більше однієї версії нормалізованих бізнес-полів, усі рядки групи отримують `KEY_CONFLICT`, інакше перша копія — кандидат, решта — `duplicate` → лише після цього посилання на *прийнятих* батьків (відхилений батько дає дитині `PARENT_REJECTED`, відсутній — `ORDER_NOT_FOUND`). Для порівняння час зводиться до UTC, гроші — до `Decimal` з двома знаками; технічні поля (`_source_key`, `source_batch_id`, `source_available_at`) не порівнюються. BLOCK — якщо не пройшов Q01 або непорожня сутність не має жодного прийнятого ключа.

*Журнал і публікація* (`pipeline/store.py`). Спершу окремою транзакцією пишеться `RUNNING`. Для `scope = test` і `--dry-run` `validated` не змінюється. Для `scope = project` *одна транзакція*: `COPY` рішень у `quality.row_decisions`, первинних payload відхилених рядків у `quarantine.records`, `quality.rule_results`; потім `DELETE` старих рядків `validated` у порядку діти → батьки (без `TRUNCATE … CASCADE`), вставка orders → order_items → delivery_events з `quality_run_id`, звірка сум за валютами і `PASS`/`WARN` з `finished_at`. Виняток відкочує все, `FAILED` пишеться окремо. Коди виходу: 0 — PASS/WARN, 2 — BLOCKED, 1 — FAILED.

= Контрольні дані S08 і тести

#rtable(
  columns: (1fr, 1.6fr, 1.6fr, 2.6fr),
  centered: (1, 2),
  [Сценарій], [Очікування], [Фактично], [Доказ],
  [normal], [24 / 0 / 0], [24 / 0 / 0, PASS], [`output/04_fixture_normal.txt`],
  [mixed], [23 / 6 / 1 з 30], [23 / 6 / 1, PASS], [`MISSING_ID`, `EVENT_TYPE_NOT_ALLOWED`, `ORDER_NOT_FOUND`, `INVALID_TIMESTAMP`, `KEY_CONFLICT` ×2; копія — duplicate],
  [incomplete], [BLOCKED], [BLOCKED, код 2], [`EXPORT_COUNT_MISMATCH:events:23!=24`],
  [зміна порядку], [ті самі], [збігаються], [5 випадкових перестановок і зворотний порядок],
)

Лічильники — accepted / rejected / duplicate для подій. `pytest -v tests/lab05` — *25 passed* без БД (`output/03_tests.txt`): також float-гроші й числовий ID, час без offset, `UA H` (відхиляється, не нормалізується), однакове замовлення в core і API (1 accepted + 1 duplicate), конфлікт версій з `PARENT_REJECTED` для дітей, Q09/Q10 як попередження, неповний або змінений експорт.

= Робочий запуск: кількості й quarantine

`python -m pipeline quality --student S08 --input runtime/source_01 --reference-time 2026-09-08T08:00:00Z` → run `39ba81dd-33a2-4406-bc10-de91762e5cfc`, статус *WARN*, код 0. До запуску `validated` був порожній (0 / 0 / 0).

#rtable(
  columns: (2.2fr, 1fr, 1fr, 1fr, 1fr, 1fr),
  centered: (1, 2, 3, 4, 5),
  [Сутність], [input], [accepted], [rejected], [duplicate], [Баланс],
  [orders (core 5996 + ЛР4 420)], [6416], [6416], [0], [0], [так],
  [items (core)], [14027], [14027], [0], [0], [так],
  [events (ЛР4)], [4064], [2208], [1856], [0], [так],
)

Input узято з manifest, баланс перевірено SQL (`sql/lab05/01_check_validated.sql`, розділ 2). Причини 1856 відхилених подій: `PAYLOAD_VERSION_NOT_SUPPORTED` — 1164, `ORDER_NOT_FOUND` — 656, `EVENT_TYPE_NOT_ALLOWED` (тип `cancelled`) — 17, обидві останні — 11, `PAYLOAD_VERSION_NOT_SUPPORTED + EVENT_TYPE_NOT_ALLOWED` — 8. За правилами: Q08 — 1200 рядків, Q07 — 667, разом 1867 порушень на 1856 рядків. Q09 (WARN) — одне замовлення `S08-O0001712`: `total_amount` 712.05 проти розрахункових 574.88; суму джерела не змінено. Дублікатів і конфліктів немає: замовлення ЛР4 не перетинаються з core.

*Приклади quarantine* (`sql/lab05/02_quarantine_examples.sql`, по одному запису на кожен набір причин; payload скорочено):

#dense[
#rtable(
  columns: (0.7fr, 0.55fr, 2.1fr, 0.6fr, 3.4fr),
  centered: (0, 1, 3),
  inset: (x: 4pt, y: 3.5pt),
  [Run], [Рядок], [reason_codes], [Таких], [Первинний payload (фрагмент)],
  [project], [1300], [`PAYLOAD_VERSION_NOT_SUPPORTED`], [1164], [`S08-EVT000051584`, `merchant_accepted`, `payload_version: 2`],
  [project], [3398], [`ORDER_NOT_FOUND`], [656], [`S08-EVT000059864` → `S08-O0007161` (немає в core і ЛР4)],
  [project], [227], [`EVENT_TYPE_NOT_ALLOWED`], [17], [`S08-EVT000050511`, `event_type: cancelled`],
  [project], [3435], [`EVENT_TYPE_NOT_ALLOWED`, `ORDER_NOT_FOUND`], [11], [`S08-EVT000059901`, `cancelled` → `S08-O0007165`],
  [project], [1717], [`PAYLOAD_VERSION_NOT_SUPPORTED`, `EVENT_TYPE_NOT_ALLOWED`], [8], [`S08-EVT000052001`, `cancelled`, `payload_version: 2`],
  [test], [24, 30], [`KEY_CONFLICT`], [2], [`S08-EVT000050356`: `courier_id` `S08-CR00031` проти `S08-CONFLICTING-COURIER`],
  [test], [26], [`MISSING_ID`], [1], [`event_id: null`, `courier_assigned`],
  [test], [27–29], [`EVENT_TYPE_NOT_ALLOWED` / `ORDER_NOT_FOUND` / `INVALID_TIMESTAMP`], [3], [`teleported`; `S08-ORDER-NOT-PRESENT`; `occurred_at: not-a-timestamp`],
)
]

Кількість записів quarantine дорівнює rejected у кожному run (1856 = 1856; для mixed 6 = 6). `validated`: 6416 / 14027 / 2208 рядків з одним `quality_run_id`; дочірніх рядків відхилених замовлень і подій без замовлення — 0.

*Гроші окремо за валютою* (`total_amount`, сума замовлень, не дохід платформи): accepted orders = `validated.orders` = незалежна сума з `core.orders` і `lab04_stg.orders` за прийнятими ключами: EUR *359.02* (33), UAH *3 876 401.31* (6340), USD *610.05* (43).

*Q10.* Суха перевірка `source_02`: `max(available_at)` = `2026-09-07T23:39:12Z`; для `2026-09-08T08:00:00Z` відставання 8.35 год — Q10 не спрацьовує; для `2026-10-15T08:00:00Z` — 896.35 год > 10 днів, Q10 = WARN. Час подій не переписувався.

= Повтор, BLOCK і rollback

Стан `validated` порівнюється md5-відбитком бізнес-полів трьох таблиць (без `quality_run_id`): orders `c8bc751f…`, order_items `5e9c14db…`, delivery_events `3abbfe2e…`.

#rtable(
  columns: (2fr, 1.5fr, 1.3fr, 2.6fr),
  centered: (1, 2),
  [Сценарій], [run_id], [Статус, код], [validated після],
  [Основний запуск], [`39ba81dd…`], [WARN, 0], [6416 / 14027 / 2208, відбиток вище],
  [Повтор того самого експорту], [`533552e6…`], [WARN, 0], [той самий відбиток, новий `quality_run_id`],
  [Новий експорт `source_02`], [`9ee50afb…`], [WARN, 0], [той самий відбиток],
  [Неповний експорт (без `events.json`)], [`b82f48fc…`], [BLOCKED, 2], [без змін, `quality_run_id` = `9ee50afb…`],
  [Збій перед COMMIT], [`e468bcb8…`], [FAILED, 1], [без змін; рішень і quarantine цього run — 0],
  [Повтор після збою], [`251a8486…`], [WARN, 0], [той самий відбиток, `quality_run_id` = `251a8486…`],
)

BLOCKED-запуск дав `EXPORT_FILE_MISSING:events.json` (ще один такий запуск, `125b7869…`, — до додавання причини у вивід CLI). Збій `--fail-before-commit` кидає виняток уже після всіх вставок і зміни статусу, тому відкат стосується і рішень, і `validated`, і статусу; у журналі лишився лише окремо записаний `FAILED` з `INJECTED_BEFORE_COMMIT`. Історія `quality` і `quarantine` не очищається: у журналі на момент фінальної перевірки 14 запусків, `core` (5996 / 14027) і `stg.lab04_records` (5450) не змінились.

= Відтворення

Повний порядок команд — у `README.md` (розділ «Лаба 5»); `DATABASE_URL` задається в терміналі з `.env.lab04` (поза Git) і ніде не друкується. Основні кроки з кореня репозиторію:

#dense[
```
uv run python lab05/run_sql.py sql/lab05/00_lab04_stg_views.sql && uv run python lab05/run_sql.py lab05/05_schema.sql
uv run python lab05/export_sources.py --student S08 --out runtime/source_01
uv run python lab05/inspect_export.py runtime/source_01
uv run python -m pytest -q tests/lab05
uv run python -m pipeline quality --student S08 --input runtime/source_01 --reference-time 2026-09-08T08:00:00Z
docker compose exec -T postgres psql -U cityflow_user -d cityflow_s08 < sql/lab05/01_check_validated.sql
```
]

Виводи всіх запусків збережено в `docs/lab05/output/` (`06_run_1.txt` … `16_quarantine_examples.txt`), числа зведено в `docs/lab05/results.md`. Повні експорти (`runtime/`), JSON-звіти запусків і секрети в Git не входять.

= Висновки

+ Контракт `cityflow_v1` з правилами Q01–Q10 реалізовано без окремого фреймворку; кожен із 24 507 вхідних рядків робочого експорту має одне рішення, баланс input = accepted + rejected + duplicate виконується для orders, items та events, а контрольні дані S08 дали очікувані 24/0/0, 23/6/1 і BLOCKED.
+ Перевірка знайшла реальні проблеми зрізу ЛР4: 1172 події з `payload_version = 2`, 36 подій типу `cancelled` поза переліком і 667 подій без замовлення в джерелах; вони в quarantine з первинним payload і причинами, а в `validated` потрапили 2208 подій.
+ Публікація атомарна й ідемпотентна: повтор і новий експорт дають той самий відбиток `validated`, а BLOCKED і FAILED його не змінюють. Правильності самих сум (Q09 лише попереджає) і повноти джерела перевірки не доводять.

= Використання ШІ

#include "ai_usage.typ"

= Контрольні запитання

#dense[
+ *Чим контракт відрізняється від одного CHECK у таблиці?* CHECK перевіряє одне поле одного рядка під час вставки й просто зупиняє її. Контракт описує всі правила разом: рівні (REJECT, DUPLICATE, BLOCK, WARN), причини, зв'язки між сутностями, повноту експорту й свіжість; результат — рішення для кожного рядка з поясненням, а не помилка вставки.
+ *Чому duplicate, rejected і BLOCKED — різні результати?* Duplicate — точна копія вже прийнятого запису: інформація не втрачається. Rejected — сам рядок непридатний і йде в quarantine з причиною. BLOCKED стосується всього запуску: джерело неповне або змінене, тому нічого не публікується.
+ *Чому відхиляються обидва записи конфліктної групи?* Для одного ключа є дві різні версії, і в даних немає ознаки, яка з них правильна. Вибір «останньої» залежав би від порядку рядків і міг би опублікувати неправильне значення; тому обидві йдуть у quarantine до з'ясування.
+ *Що відбудеться з дочірнім записом після відхилення батька?* Дитина теж відхиляється з явною причиною `PARENT_REJECTED` і потрапляє в quarantine. Вона не зникає непомітно, як після INNER JOIN, і її можна знайти й переобробити, коли батька виправлять.
+ *Чому кількість порушених правил може перевищувати rejected_count?* Один рядок може порушити кілька правил, але має одне рішення. У робочому запуску 1867 порушень (Q08 — 1200, Q07 — 667) припадають на 1856 відхилених подій: 11 подій мають і невідомий тип, і відсутнє замовлення.
+ *Як перевірити свіжість історичних даних без залежності від сьогоднішньої дати?* Передати момент перевірки явно параметром `--reference-time` і порівнювати з ним `max(available_at)`. Тоді результат відтворюваний: для `2026-09-08T08:00:00Z` Q10 не спрацьовує, для `2026-10-15T08:00:00Z` — WARN, незалежно від годинника комп'ютера.
+ *Що залишається в БД після помилки перед COMMIT?* Лише запис журналу: `RUNNING` (окрема транзакція до початку роботи), змінений окремо на `FAILED` з кодом помилки. Рішення, quarantine, результати правил і заміна `validated` відкочуються; попередній snapshot залишається.
+ *Чому правильний SHA-256 не доводить правильності суми замовлення?* SHA-256 доводить лише, що байти файла не змінились після створення manifest. Якщо сума була неправильною вже в джерелі, хеш її не виявить; це перевіряють бізнес-правила, наприклад Q09.
]
