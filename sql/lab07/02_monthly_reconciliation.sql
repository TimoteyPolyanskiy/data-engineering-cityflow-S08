-- Lab 7: delivered orders per Europe/Kyiv month and currency, source fact vs mart.
-- The lab 3 view (lab03_cf.v_daily_orders) covers only its fixed period 2025-09 and
-- reads core.orders; it is shown for that month as an independent third result.
WITH src AS (
    SELECT date_trunc('month', created_at AT TIME ZONE 'Europe/Kyiv')::date AS month,
           currency, count(*) AS orders, sum(total_amount) AS amount
    FROM dwh.fact_orders WHERE order_status = 'delivered' GROUP BY 1, 2
), mart AS (
    SELECT date_trunc('month', report_date)::date AS month,
           currency, sum(order_count) AS orders, sum(order_amount) AS amount
    FROM analytics.mart_orders_daily GROUP BY 1, 2
), lab03 AS (
    SELECT date_trunc('month', report_date)::date AS month,
           currency, sum(order_count) AS orders, sum(order_amount) AS amount
    FROM lab03_cf.v_daily_orders GROUP BY 1, 2
)
SELECT to_char(COALESCE(s.month, m.month), 'YYYY-MM') AS month,
       COALESCE(s.currency, m.currency) AS currency,
       s.orders AS source_orders, s.amount AS source_amount,
       m.orders AS mart_orders,   m.amount AS mart_amount,
       COALESCE(m.orders, 0) - COALESCE(s.orders, 0) AS diff_orders,
       COALESCE(m.amount, 0) - COALESCE(s.amount, 0) AS diff_amount,
       l.orders AS lab03_orders,  l.amount AS lab03_amount
FROM src s
FULL JOIN mart m ON m.month = s.month AND m.currency = s.currency
LEFT JOIN lab03 l ON l.month = COALESCE(s.month, m.month) AND l.currency = COALESCE(s.currency, m.currency)
ORDER BY 1, 2;

-- Totals per currency (all months)
SELECT s.currency, s.orders AS source_orders, s.amount AS source_amount,
       m.orders AS mart_orders, m.amount AS mart_amount
FROM (SELECT currency, count(*) AS orders, sum(total_amount) AS amount
      FROM dwh.fact_orders WHERE order_status = 'delivered' GROUP BY 1) s
JOIN (SELECT currency, sum(order_count) AS orders, sum(order_amount) AS amount
      FROM analytics.mart_orders_daily GROUP BY 1) m USING (currency)
ORDER BY 1;

-- Lab 3 period 2025-09: the lab 3 view vs the mart, all daily metrics, and the
-- delivered keys of core (lab 3 input) vs dwh (lab 7 input) for that month.
SELECT 'lab03_cf.v_daily_orders' AS result, currency, sum(order_count) AS orders,
       sum(order_amount) AS amount, sum(accepted_units) AS units,
       sum(orders_without_items) AS without_items
FROM lab03_cf.v_daily_orders GROUP BY currency
UNION ALL
SELECT 'analytics.mart_orders_daily', currency, sum(order_count), sum(order_amount),
       sum(known_units), sum(orders_without_items)
FROM analytics.mart_orders_daily
WHERE report_date >= DATE '2025-09-01' AND report_date < DATE '2025-10-01'
GROUP BY currency
ORDER BY currency, result;

SELECT (SELECT count(*) FROM (
          SELECT order_id FROM lab03_cf.v_period_orders WHERE order_status = 'delivered'
          EXCEPT ALL
          SELECT order_id FROM dwh.fact_orders WHERE order_status = 'delivered'
             AND date_key >= DATE '2025-09-01' AND date_key < DATE '2025-10-01') a) AS lab03_only,
       (SELECT count(*) FROM (
          SELECT order_id FROM dwh.fact_orders WHERE order_status = 'delivered'
             AND date_key >= DATE '2025-09-01' AND date_key < DATE '2025-10-01'
          EXCEPT ALL
          SELECT order_id FROM lab03_cf.v_period_orders WHERE order_status = 'delivered') b) AS dwh_only;

-- Row-level: every daily row of lab 3 has the same values in the mart (merchant_id -> merchant_key)
SELECT count(*) AS lab03_rows,
       count(*) FILTER (WHERE m.order_count = l.order_count AND m.order_amount = l.order_amount
                          AND m.avg_order_amount = l.avg_order_amount
                          AND m.known_units = l.accepted_units
                          AND m.orders_without_items = l.orders_without_items) AS equal_rows
FROM lab03_cf.v_daily_orders l
JOIN dwh.dim_merchant dm ON dm.merchant_id = l.merchant_id
LEFT JOIN analytics.mart_orders_daily m
       ON m.report_date = l.report_date AND m.merchant_key = dm.merchant_key AND m.currency = l.currency;
