-- grain: report_date (order creation day, Europe/Kyiv) x merchant_key x currency;
-- delivered orders only. Items are reduced to one row per order before the LEFT JOIN,
-- so every order (also one without items) is counted exactly once.
WITH selected_orders AS (
    SELECT order_id, merchant_key, currency, total_amount,
           (created_at AT TIME ZONE 'Europe/Kyiv')::date AS report_date
    FROM {{ ref('int_orders') }}
    WHERE order_status = 'delivered'
), orders_with_items AS (
    SELECT o.report_date, o.merchant_key, o.currency, o.order_id, o.total_amount,
           COALESCE(i.known_units, 0) AS known_units,
           (i.order_id IS NULL)       AS has_no_items
    FROM selected_orders o
    LEFT JOIN {{ ref('int_items_by_order') }} i ON i.order_id = o.order_id
), daily AS (
    SELECT report_date, merchant_key, currency,
           COUNT(*)                                  AS order_count,
           SUM(total_amount)                         AS order_amount,
           ROUND(SUM(total_amount) / COUNT(*), 2)    AS avg_order_amount,
           SUM(known_units)                          AS known_units,
           COUNT(*) FILTER (WHERE has_no_items)      AS orders_without_items
    FROM orders_with_items
    GROUP BY report_date, merchant_key, currency
)
-- current merchant name is joined after aggregation (merchant_key is unique in dim_merchant)
SELECT d.report_date, d.merchant_key, m.merchant_name, d.currency,
       d.order_count, d.order_amount, d.avg_order_amount,
       d.known_units, d.orders_without_items
FROM daily d
LEFT JOIN {{ source('warehouse', 'dim_merchant') }} m ON m.merchant_key = d.merchant_key
