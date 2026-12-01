-- Lab 7: concrete examples from S08 data (target dev).
-- 1) Daily groups with orders without items: is there a group that also has orders with items?
SELECT count(*) FILTER (WHERE orders_without_items > 0)                               AS groups_with_itemless,
       count(*) FILTER (WHERE orders_without_items > 0 AND orders_without_items < order_count) AS mixed_groups
FROM analytics.mart_orders_daily;

-- 2) One daily group with an order without items (orders, then the mart row)
WITH g AS (
    SELECT report_date, merchant_key, currency FROM analytics.mart_orders_daily
    WHERE orders_without_items > 0 ORDER BY report_date, merchant_key, currency LIMIT 1
)
SELECT o.order_id, o.total_amount, o.currency, coalesce(i.known_units, 0) AS known_units,
       (i.order_id IS NULL) AS no_items
FROM analytics.int_orders o
JOIN g ON g.merchant_key = o.merchant_key AND g.currency = o.currency
      AND g.report_date = (o.created_at AT TIME ZONE 'Europe/Kyiv')::date
LEFT JOIN analytics.int_items_by_order i ON i.order_id = o.order_id
WHERE o.order_status = 'delivered' ORDER BY o.order_id;

SELECT m.* FROM analytics.mart_orders_daily m
WHERE orders_without_items > 0 ORDER BY report_date, merchant_key, currency LIMIT 1;

-- 3) Busiest daily group with items: orders and the mart row
SELECT * FROM analytics.mart_orders_daily
WHERE orders_without_items = 0 ORDER BY order_count DESC, report_date LIMIT 1;

-- 4) One measured delivery and one with only the delivered time
(SELECT 'measured' AS kind, t.* FROM analytics.int_delivery_times t
  WHERE has_valid_duration ORDER BY delivery_id LIMIT 1)
UNION ALL
(SELECT 'not measured', t.* FROM analytics.int_delivery_times t
  WHERE NOT has_valid_duration AND delivered_at IS NOT NULL ORDER BY delivery_id LIMIT 1);

-- 5) A daily delivery row with both measured and missing deliveries
SELECT * FROM analytics.mart_delivery_daily
WHERE measured_count > 0 AND missing_duration_count > 0
ORDER BY report_date, merchant_key LIMIT 1;

-- 6) Delivery mart totals
SELECT sum(delivery_count) AS deliveries, sum(measured_count) AS measured,
       sum(missing_duration_count) AS missing,
       round(sum(total_duration_minutes), 2) AS total_minutes,
       round(sum(total_duration_minutes) / nullif(sum(measured_count), 0), 2) AS avg_minutes
FROM analytics.mart_delivery_daily;
