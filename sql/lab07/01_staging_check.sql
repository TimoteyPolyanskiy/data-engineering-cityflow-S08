-- Lab 7: row counts and key differences, source table vs staging view (target dev).
-- key_differences = keys only in source + keys only in staging (EXCEPT ALL keeps duplicates).
SELECT 'dwh.fact_orders' AS source,
       (SELECT count(*) FROM dwh.fact_orders) AS source_rows,
       (SELECT count(*) FROM analytics.stg_orders) AS staging_rows,
       (SELECT count(*) FROM (SELECT order_id FROM dwh.fact_orders
                              EXCEPT ALL SELECT order_id FROM analytics.stg_orders) a)
     + (SELECT count(*) FROM (SELECT order_id FROM analytics.stg_orders
                              EXCEPT ALL SELECT order_id FROM dwh.fact_orders) b) AS key_differences
UNION ALL
SELECT 'dwh.fact_order_items',
       (SELECT count(*) FROM dwh.fact_order_items),
       (SELECT count(*) FROM analytics.stg_items),
       (SELECT count(*) FROM (SELECT order_item_id FROM dwh.fact_order_items
                              EXCEPT ALL SELECT order_item_id FROM analytics.stg_items) a)
     + (SELECT count(*) FROM (SELECT order_item_id FROM analytics.stg_items
                              EXCEPT ALL SELECT order_item_id FROM dwh.fact_order_items) b)
UNION ALL
SELECT 'validated.delivery_events',
       (SELECT count(*) FROM validated.delivery_events),
       (SELECT count(*) FROM analytics.stg_events),
       (SELECT count(*) FROM (SELECT event_id FROM validated.delivery_events
                              EXCEPT ALL SELECT event_id FROM analytics.stg_events) a)
     + (SELECT count(*) FROM (SELECT event_id FROM analytics.stg_events
                              EXCEPT ALL SELECT event_id FROM validated.delivery_events) b);

-- Rows of the intermediate models and the marts
SELECT 'int_orders' AS model, count(*) AS rows FROM analytics.int_orders
UNION ALL SELECT 'int_items_by_order', count(*) FROM analytics.int_items_by_order
UNION ALL SELECT 'int_delivery_times', count(*) FROM analytics.int_delivery_times
UNION ALL SELECT 'mart_orders_daily', count(*) FROM analytics.mart_orders_daily
UNION ALL SELECT 'mart_delivery_daily', count(*) FROM analytics.mart_delivery_daily;
