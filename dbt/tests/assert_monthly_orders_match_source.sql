-- Monthly order_count / order_amount of the mart equal the delivered orders of the
-- source fact for the same Europe/Kyiv month boundaries and the same currency.
WITH source_months AS (
    SELECT date_trunc('month', created_at AT TIME ZONE 'Europe/Kyiv')::date AS month,
           currency, COUNT(*) AS order_count, SUM(total_amount) AS order_amount
    FROM {{ source('order_source', 'fact_orders') }}
    WHERE order_status = 'delivered'
    GROUP BY 1, 2
), mart_months AS (
    SELECT date_trunc('month', report_date)::date AS month,
           currency, SUM(order_count) AS order_count, SUM(order_amount) AS order_amount
    FROM {{ ref('mart_orders_daily') }}
    GROUP BY 1, 2
)
SELECT COALESCE(s.month, m.month) AS month, COALESCE(s.currency, m.currency) AS currency,
       s.order_count AS source_orders, m.order_count AS mart_orders,
       s.order_amount AS source_amount, m.order_amount AS mart_amount
FROM source_months s
FULL JOIN mart_months m ON m.month = s.month AND m.currency = s.currency
WHERE s.order_count IS DISTINCT FROM m.order_count
   OR s.order_amount IS DISTINCT FROM m.order_amount
