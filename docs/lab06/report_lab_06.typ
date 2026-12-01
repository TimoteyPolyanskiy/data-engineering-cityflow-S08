#import "template.typ": *

#show: report.with(
  lab-number: "6",
  discipline: "Методи та технології інженерії даних",
  topic: "Проєктування та завантаження аналітичного сховища",
  course: "3",
  group: "ФЕП-34",
  student: "Полянський Тимотей",
  reviewer: "ас. Фостяк Маркіян Романович",
  year: 2026,
  pages: 5,
)

= Мета, середовище та джерела

*Мета:* побудувати сховище CityFlow з фактами й вимірами, зберегти історичні суми, реалізувати два способи оновлення довідників — перезапис атрибутів (SCD Type 1) і збереження їхньої історії (SCD Type 2) — та перевірити, що повторне завантаження не змінює ключі й не створює зайвих версій.

#rtable(
  columns: (1.2fr, 3fr),
  [Параметр], [Значення],
  [Студент], [Полянський Тимотей, група ФЕП-34, `student_id: S08`],
  [Середовище], [Python 3.14.8 (uv; `psycopg` 3.3.6, `pytest` 9.1.1), PostgreSQL 16.15 у Docker (`postgres:16-alpine`, БД `cityflow_s08`)],
  [Репозиторій], [#link("https://github.com/TimoteyPolyanskiy/data-engineering-cityflow-S08")[github.com/TimoteyPolyanskiy/data-engineering-cityflow-S08], гілка `lab/06-warehouse` (від `lab/05-data-quality`), Pull Request: #link("https://github.com/TimoteyPolyanskiy/data-engineering-cityflow-S08/pull/6")[pull/6]],
  [Входи], [`core.customers` (800), `core.merchants` (42), `core.products` (531) — ЛР2; `validated.orders` (6416), `validated.order_items` (14027) — ЛР5; `lab06/changes/S08/customers_delta.csv` (18 рядків, SHA-256 `68570cf47112074f…74edbb3b1e`) і `products_delta.csv` (30 рядків, `4ec6b41531a40a64…57d816c8a6`) з `batch_03_dimensions` (архів `DE_Lab_06.zip`, `59b911884efc089b…2d49de8`). `core` і `validated` лише читаються],
  [Власні файли], [`pipeline/warehouse.py` (команда `python -m pipeline warehouse`), `sql/lab06/` (таблиці входу, стан, звірка, докази SCD), `tests/lab06/`, `scripts/lab06/` (ERD, сценарії зупинки), `docs/lab06/` (`model.md`, `erd.png`, `reconciliation.csv`, `scd_evidence.md`, `results.md`)],
)

= Модель сховища

#fig("erd.png", [ERD схеми `dwh`: два факти використовують спільні виміри клієнта, закладу й дати; позиції ще й вимір товару], width: 96%)

#dense[
#rtable(
  columns: (1.15fr, 2.6fr, 2.2fr),
  inset: (x: 4pt, y: 3.5pt),
  [Таблиця], [Grain — що означає один рядок], [Ключ],
  [`dim_customer`], [одна версія клієнта, інтервал `[valid_from, valid_to)` (SCD2 за `city`)], [`customer_key` (identity); BK `customer_id`],
  [`dim_merchant`], [один заклад], [`merchant_key`; BK `merchant_id`],
  [`dim_product`], [один товар у поточному описі (SCD1 за ціною й `is_active`)], [`product_key`; BK `product_id`],
  [`dim_date`], [одна календарна дата; 373 дати 2025-09-01 … 2026-09-08], [`date_key` типу `date`],
  [`fact_orders`], [одне прийняте замовлення], [`order_id`; FK клієнт, заклад, дата],
  [`fact_order_items`], [одна прийнята позиція], [`order_item_id`; `order_id`; FK клієнт, заклад, товар, дата],
)
]

`date_key = (created_at AT TIME ZONE 'Europe/Kyiv')::date`, позиція бере дату свого замовлення. Суми беруться лише з `validated`; поточна ціна товару історичну не замінює, валюти не змішуються. 422 замовлення без позицій (420 зі зрізу ЛР4 і 2 з core) лишаються у `fact_orders` без вигаданих позицій. Початкова версія кожного клієнта має `valid_from = '-infinity'`: атрибути snapshot `core` прийнято чинними для всієї попередньої історії — це навчальне припущення, а не відновлена історія.

= Завантажувач `pipeline warehouse`

Кожен запуск — *одна транзакція* (`run_warehouse` у `pipeline/warehouse.py`):
+ виміри: додаються лише відсутні business keys (`ON CONFLICT DO NOTHING`); атрибути з `core` наявних рядків не перезаписують, `TRUNCATE` не використовується;
+ з `--changes`: рядки CSV зберігаються в `lab06_input` (за SHA-256 файла), далі Type 1 і Type 2 (розділ 5);
+ `dim_date` — `generate_series` від мінімальної до максимальної дати прийнятих замовлень;
+ уже завантажене замовлення чи позиція, яких немає у `validated`, зупиняють запуск (`ORDER_DISAPPEARED`);
+ зіставлення ключів: версія клієнта — `created_at >= valid_from AND created_at < COALESCE(valid_to, 'infinity')`; якщо відповідність не рівно одна або немає закладу чи товару — `DIMENSION_KEY_NOT_FOUND` з прикладом ключа;
+ `INSERT … ON CONFLICT DO UPDATE … WHERE (…) IS DISTINCT FROM (…)` для обох фактів: незмінний рядок не оновлюється, тому `warehouse_modified_at` (час публікації) змінюється лише разом із бізнес-полями чи ключами;
+ звірка: `EXCEPT ALL` ключів в обидва боки й суми за валютами; розбіжність відкочує все.

Зупинки перевірено сценаріями в транзакції, яка завжди відкочується (`scripts/lab06/check_stops.py`): видалене з `validated` замовлення `S08-O0000001` → `ORDER_DISAPPEARED: 1 order(s)`; те саме замовлення з клієнтом без версії → `DIMENSION_KEY_NOT_FOUND`. Стан `dwh` і `validated` після цього не змінився.

= Початкове завантаження і звірка

Перший запуск вставив 42 заклади, 531 товар, 800 початкових версій клієнтів, *6416* фактів замовлень і *14027* фактів позицій.

#grid(
  columns: (1fr, 1.25fr),
  gutter: 10pt,
  rtable(
    columns: (2.6fr, 1fr),
    centered: (1,),
    [Перевірка ключів (EXCEPT ALL)], [Рядків],
    [orders: validated − dwh], [0],
    [orders: dwh − validated], [0],
    [items: validated − dwh], [0],
    [items: dwh − validated], [0],
  ),
  rtable(
    columns: (1.7fr, 0.7fr, 1.4fr, 1.4fr),
    centered: (1, 2, 3),
    [Міра], [Вал.], [validated], [dwh],
    [`total_amount`], [EUR], [359.02], [359.02],
    [`total_amount`], [UAH], [3 876 401.31], [3 876 401.31],
    [`total_amount`], [USD], [610.05], [610.05],
    [`line_total`], [EUR], [305.42], [305.42],
    [`line_total`], [UAH], [3 179 134.01], [3 179 134.01],
    [`line_total`], [USD], [511.46], [511.46],
  ),
)

Суми замовлень і позицій звіряються *окремо* зі своїми джерелами й між собою не прирівнюються. Кожне з 6416 замовлень має рівно одну версію клієнта, чинну на `created_at`. Таблиця звірки — `docs/lab06/reconciliation.csv`.

= SCD Type 1 і Type 2

*Type 1 (товари).* Оновлення лише для `updated_at > source_version_at`; той самий `updated_at` з тими самими значеннями — повтор, з іншими — помилка `SCD1_CONFLICT`. Delta S08: 30 рядків, 30 оновлено, 0 unmatched. Приклад `S08-P000011` (Greek Salad): `unit_price_uah` 235.46 → 268.10, `source_version_at` `-infinity` → `2026-09-23 08:00:00+00`, `product_key` той самий. Його 97 проданих позицій зберегли свої `unit_price` (5.62 … 246.99) і `SUM(line_total)` = 27 386.46 UAH; md5 усіх рядків `fact_order_items` до й після delta однаковий — нова ціна не перерахувала старі продажі.

*Type 2 (місто клієнта).* Зміни обробляються за зростанням `updated_at`: якщо місто справді інше — поточна версія закривається (`valid_to = updated_at`, `is_current = false`) і вставляється нова з новим `customer_key`; те саме місто версії не створює; версія з тим самим `(customer_id, valid_from)` — повтор або `SCD2_CONFLICT`; невідомі ID і зміни, раніші за поточну `valid_from`, відкладаються. З 18 рядків delta — *6 нових версій*, 12 без змін, 0 відкладених; версій клієнтів 800 → 806.

#dense[
#rtable(
  columns: (1.3fr, 1fr, 1fr, 1.7fr),
  centered: (1, 2),
  inset: (x: 4pt, y: 3pt),
  [customer_id], [Було (core)], [Стало], [valid_from нової версії],
  [`S08-C000617`], [Dnipro], [Odesa], [2026-09-23 04:00:00+00],
  [`S08-C000742`], [Dnipro], [Lviv], [2026-09-23 21:00:00+00],
  [`S08-C000306`], [Dnipro], [Kyiv], [2026-09-24 00:00:00+00],
  [`S08-C000515`], [Kyiv], [Dnipro], [2026-09-24 10:00:00+00],
  [`S08-C000245`], [Kyiv], [Dnipro], [2026-09-24 16:00:00+00],
  [`S08-C000486`], [Kyiv], [Lviv], [2026-09-24 17:00:00+00],
)
]

#grid(
  columns: (1.05fr, 1fr),
  gutter: 10pt,
  rtable(
    columns: (0.9fr, 0.9fr, 1.7fr, 1.7fr),
    centered: (0,),
    inset: (x: 4pt, y: 4pt),
    [key], [city], [valid_from], [valid_to],
    [8], [Kyiv], [-infinity], [2026-09-24 10:00Z],
    [804], [Dnipro], [2026-09-24 10:00Z], [NULL (поточна)],
  ),
  rtable(
    columns: (2fr, 1fr, 1fr),
    centered: (1, 2),
    inset: (x: 4pt, y: 4pt),
    [Момент (VALUES)], [Очік.], [Факт.],
    [`updated_at` − 1 мкс], [стара], [Kyiv],
    [точно `updated_at`], [нова], [Dnipro],
    [2026-10-01 12:00Z], [нова], [Dnipro],
  ),
)

Історія `S08-C000515` (Kyiv → Dnipro) і три моменти межі, перевірені `SELECT` з `VALUES` без вигаданих замовлень: інтервал піввідкритий, тому точно в `updated_at` діє вже нова версія. Фактів після змін немає (останнє замовлення — 2026-09-07, зміни — з 2026-09-22); це властивість набору. Наданий `lab06/06_check_scd.sql`: *0 рядків* у кожному з трьох запитів (одна поточна версія, немає перетину інтервалів, факт належить інтервалу своєї версії).

= Повторний запуск

Стан порівнюється запитом `sql/lab06/01_state.sql`: кількості, суми за валютами, md5 відповідностей business key → surrogate key, атрибутів товарів і всіх колонок фактів, розподіл `warehouse_modified_at`.

#rtable(
  columns: (2.1fr, 1fr, 1fr, 3.2fr),
  centered: (1, 2),
  [Запуск], [Нові версії], [Факти змінено], [Стан після],
  [baseline], [—], [6416 + 14027 вставлено], [800 версій; усі факти з `warehouse_modified_at` першої публікації],
  [delta], [6], [0], [806 версій; товари оновлено; md5 фактів і `warehouse_modified_at` ті самі],
  [delta повторно], [0 (6 repeat)], [0], [вивід `01_state.sql` побайтово збігається зі станом після delta],
  [baseline повторно], [0], [0], [побайтово той самий; ціни товарів не повернулись до значень `core`],
)

Ключі закладів, товарів і клієнтів (md5 відповідностей) після повторів не змінились; нових версій без справжньої зміни міста не з'явилось. Ідентичність станів перевірено `diff` збережених виводів `03_state_after_delta_1.txt`, `04_state_after_delta_2.txt` і `05_state_after_baseline_2.txt` — відмінностей немає; той самий стан і після сценаріїв зупинки (`09_state_after_stops.txt`).

= Відтворення

Повний порядок команд — `README.md` (розділ «Лаба 6»); `DATABASE_URL` задається в терміналі з `.env.lab04` (поза Git). Основне з кореня репозиторію:

#dense[
```
uv run python lab06/run_sql.py lab06/06_schema.sql && uv run python lab06/run_sql.py sql/lab06/00_input_tables.sql
uv run python -m pytest -q tests/lab06                                       # 13 passed
uv run python -m pipeline warehouse --student S08                            # baseline
uv run python -m pipeline warehouse --student S08 --changes lab06/changes/S08    # delta (і її повтор)
uv run python lab06/run_sql.py lab06/06_check_scd.sql
docker compose exec -T postgres psql -U cityflow_user -d cityflow_s08 < sql/lab06/01_state.sql
```
]

Виводи всіх запусків — `docs/lab06/output/` (`02_baseline_1.txt` … `09_stops.txt`), підсумок — `docs/lab06/results.md`. ERD будується скриптом `scripts/lab06/build_erd.py` з колонок наданого DDL, таблиця звірки — запитом `sql/lab06/04_reconciliation_csv.sql`.

= Висновки

+ Побудовано зіркову схему `dwh` з 4 вимірів і 2 фактів із явним grain; факти точно відповідають `validated`: 6416 замовлень і 14027 позицій, `EXCEPT ALL` в обидва боки — 0, суми `total_amount` і `line_total` збігаються окремо для EUR, UAH і USD.
+ Type 1 оновив 30 товарів без зміни історичних продажів; Type 2 створив 6 версій клієнтів лише для справжніх змін міста з піввідкритою межею `[valid_from, valid_to)`, що підтверджено трьома моментами й `06_check_scd.sql` (0 рядків).
+ Завантаження ідемпотентне: повтор delta і baseline не змінює ключів, фактів і `warehouse_modified_at`; зникнення ключа або відсутня версія клієнта зупиняють публікацію. Припущення: початкова історія міста (`-infinity`) прийнята, а не відновлена.

= Використання ШІ

#include "ai_usage.typ"

= Контрольні запитання

#dense[
+ *Чим grain fact_orders відрізняється від fact_order_items?* Рядок `fact_orders` — одне замовлення з його сумою; рядок `fact_order_items` — одна позиція (товар, кількість, ціна). Одне замовлення має кілька позицій або жодної, тому суму замовлення не можна підсумовувати після JOIN з позиціями.
+ *Навіщо зберігати business key поряд із surrogate key?* Surrogate key внутрішній і для клієнта змінюється з кожною версією; business key (`customer_id`) пов'язує всі версії з джерелом. За ним знаходять поточну версію, застосовують delta і звіряють сховище з джерелом.
+ *Чому нова ціна товару не змінює старий line_total?* `line_total` і `unit_price` — факт продажу за тією ціною, що діяла тоді; вони беруться з позиції, а не з виміру. Type 1 змінює лише поточний опис товару; у нас 97 продажів `S08-P000011` зберегли суму 27 386.46 UAH.
+ *Яка версія клієнта діє точно у valid_to старої версії?* Нова: інтервал `[valid_from, valid_to)` не включає праву межу, а `valid_from` нової дорівнює `valid_to` старої. Перевірено: о 10:00:00 — Dnipro, за мікросекунду до того — Kyiv.
+ *Чому факт не можна завжди приєднувати до is_current = true?* Тоді старе замовлення отримало б атрибути клієнта, які з'явились пізніше (нове місто), і історичні звіти змінювались би з кожною зміною виміру. Версію треба обирати за часом факту.
+ *Як loader відрізняє повтор від нової зміни?* Порівнює `updated_at` з наявними версіями: якщо версія з тим самим `valid_from` (або `source_version_at`) уже є і значення ті самі — це повтор, нічого не робиться; ті самі час і інші значення — конфлікт; новіший час і інше місто чи ціна — нова зміна.
+ *Чому початкова історія міста є припущенням, а не відновленим фактом?* Джерело дає лише поточний snapshot без попередніх версій. Ми не знаємо, де клієнт жив раніше, тому приймаємо, що місто з snapshot діяло з `-infinity`; це домовленість для навчання.
+ *Чим warehouse_modified_at відрізняється від created_at і updated_at джерела?* `created_at` — коли створено замовлення, `updated_at` — коли в джерелі змінився атрибут виміру. `warehouse_modified_at` — технічний час, коли сховище змінило бізнес-стан факту; він потрібен інкрементальній моделі наступної роботи.
]
