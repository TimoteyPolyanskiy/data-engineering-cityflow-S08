-- Increment check: int_orders has exactly the rows of its source (all fields,
-- duplicates kept by EXCEPT ALL), whether built incrementally or by --full-refresh.
WITH src AS (
    SELECT order_id, customer_key, merchant_key, date_key, created_at, order_status,
           currency, subtotal_amount, delivery_fee, discount_amount, total_amount,
           warehouse_modified_at
    FROM {{ source('order_source', 'fact_orders') }}
), dst AS (
    SELECT order_id, customer_key, merchant_key, date_key, created_at, order_status,
           currency, subtotal_amount, delivery_fee, discount_amount, total_amount,
           warehouse_modified_at
    FROM {{ ref('int_orders') }}
)
SELECT 'source_only' AS difference, missing.*
FROM (TABLE src EXCEPT ALL TABLE dst) AS missing
UNION ALL
SELECT 'target_only' AS difference, extra.*
FROM (TABLE dst EXCEPT ALL TABLE src) AS extra
