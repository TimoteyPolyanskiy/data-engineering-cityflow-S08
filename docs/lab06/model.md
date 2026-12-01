# ЛР6 — модель сховища `dwh` (S08)

DDL — наданий `lab06/06_schema.sql` (без змін). ERD — `erd.png` (`scripts/lab06/build_erd.py`).
Джерела: `core.customers / merchants / products` (ЛР2, лише читання), `validated.orders / order_items` (ЛР5, лише читання), `lab06/changes/S08/*.csv` (зміни вимірів).

| Таблиця | Grain: що означає один рядок | Ключ | Джерело |
|---|---|---|---|
| `dim_customer` | одна **версія** клієнта (SCD Type 2 за `city`) з інтервалом дії `[valid_from, valid_to)` | `customer_key` (identity, surrogate); бізнес-ключ `customer_id`; `UNIQUE(customer_id, valid_from)`; одна поточна версія — частковий унікальний індекс | `core.customers` + `customers_delta.csv` |
| `dim_merchant` | один заклад | `merchant_key` (identity); унікальний `merchant_id` | `core.merchants` |
| `dim_product` | один товар у поточному описі (SCD Type 1 за `unit_price_uah`, `is_active`) | `product_key` (identity); унікальний `product_id`; `source_version_at` — версія опису | `core.products` + `products_delta.csv` |
| `dim_date` | одна календарна дата | `date_key` типу `date` (природний ключ, surrogate не потрібен) | `generate_series` від мінімальної до максимальної дати прийнятих замовлень |
| `fact_orders` | одне прийняте замовлення | `order_id`; FK `customer_key`, `merchant_key`, `date_key` | `validated.orders` |
| `fact_order_items` | одна прийнята позиція замовлення | `order_item_id`; `order_id` → `fact_orders`; FK `customer_key`, `merchant_key`, `product_key`, `date_key` | `validated.order_items` + ключі батьківського замовлення |

## Правила
- `date_key = (created_at AT TIME ZONE 'Europe/Kyiv')::date` — дата створення замовлення за київським часом; позиція бере дату свого замовлення. `dim_date` покриває 2025-09-01 … 2026-09-08 (373 дати) — весь діапазон прийнятих замовлень.
- Версія клієнта для факту обирається за `created_at`: `created_at >= valid_from AND created_at < COALESCE(valid_to, 'infinity')`. Якщо відповідність не рівно одна, або немає закладу/товару — завантаження зупиняється (`DIMENSION_KEY_NOT_FOUND`) і показує ключ; факт не губиться і не підставляється «невідомий об'єкт».
- Суми — лише з `validated`: `total_amount` і частини суми з `validated.orders`, `quantity`, `unit_price`, `line_total` з `validated.order_items`. Поточна `dim_product.unit_price_uah` історичну ціну не замінює. Валюти не змішуються; `fact_orders.total_amount` не підсумовується після JOIN з позиціями (fan-out з ЛР3).
- Замовлення без позицій лишаються у `fact_orders` (422: 420 із зрізу ЛР4 + 2 з core); позицій з кількістю 0 не створюємо. Кількість замовлень і кількість проданих одиниць — різні показники.
- Невідоме `city` зберігається як `NULL`; атрибути порівнюються через `IS DISTINCT FROM`.
- `warehouse_modified_at` — технічний час зміни бізнес-стану факту в сховищі (час публікації транзакції), не час події. Для незмінних фактів зберігається старе значення.

## Початкова версія клієнта: навчальне припущення
Початкова версія кожного клієнта має `valid_from = '-infinity'`, `valid_to = NULL`, `is_current = true`: атрибути доступного snapshot `core.customers` вважаються чинними для всієї попередньої історії. Це **не доведена історія** — попередніх версій джерела немає, тому справжнє місто клієнта до зміни відновити неможливо.

## Що робить повтор
- Baseline лише **додає відсутні** business keys у виміри (`ON CONFLICT DO NOTHING` / `NOT EXISTS`); старі атрибути з `core` не повертають стару ціну товару й не стирають версії клієнта. `TRUNCATE` вимірів не використовується.
- Delta: Type 1 — оновлення лише для новішого `updated_at` > `source_version_at`; той самий `updated_at` з тими самими значеннями — повтор, з іншими — помилка. Type 2 — нова версія лише при справжній зміні міста; версія з тим самим `(customer_id, valid_from)` і тим самим містом — повтор, з іншим — помилка; невідомі ID і зміни, раніші за поточну `valid_from`, відкладаються.
- Факти — `INSERT … ON CONFLICT DO UPDATE … WHERE (…) IS DISTINCT FROM (…)`: незмінний рядок не оновлюється, `warehouse_modified_at` лишається.
- Уже прийнятий ключ, якого немає в новому `validated`, зупиняє публікацію (`ORDER_DISAPPEARED`, `ITEM_DISAPPEARED`).
