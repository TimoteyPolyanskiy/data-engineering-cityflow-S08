-- Lab 7: metrics computed directly from the sources vs the marts (target dev).
WITH delivered AS (
    SELECT order_id FROM dwh.fact_orders WHERE order_status = 'delivered'
), ev AS (
    SELECT delivery_id,
           min(occurred_at) FILTER (WHERE event_type = 'courier_picked_up') AS picked,
           max(occurred_at) FILTER (WHERE event_type = 'delivered')         AS done
    FROM validated.delivery_events GROUP BY delivery_id
)
SELECT 'known_units of delivered orders' AS metric,
       (SELECT coalesce(sum(i.quantity), 0) FROM dwh.fact_order_items i JOIN delivered d USING (order_id)) AS source_value,
       (SELECT sum(known_units) FROM analytics.mart_orders_daily) AS mart_value
UNION ALL
SELECT 'delivered orders without items',
       (SELECT count(*) FROM delivered d WHERE NOT EXISTS
            (SELECT 1 FROM dwh.fact_order_items i WHERE i.order_id = d.order_id)),
       (SELECT sum(orders_without_items) FROM analytics.mart_orders_daily)
UNION ALL
SELECT 'all delivery_id',
       (SELECT count(DISTINCT delivery_id) FROM validated.delivery_events),
       (SELECT sum(delivery_count) FROM analytics.mart_delivery_daily)
UNION ALL
SELECT 'deliveries with a valid pair of times',
       (SELECT count(*) FROM ev WHERE picked IS NOT NULL AND done IS NOT NULL AND done >= picked),
       (SELECT sum(measured_count) FROM analytics.mart_delivery_daily)
UNION ALL
SELECT 'deliveries with a missing or invalid pair',
       (SELECT count(*) FROM ev WHERE NOT (picked IS NOT NULL AND done IS NOT NULL AND done >= picked)),
       (SELECT sum(missing_duration_count) FROM analytics.mart_delivery_daily)
UNION ALL
SELECT 'total measured minutes (2 decimals)',
       (SELECT round(sum(extract(epoch FROM done - picked) / 60.0), 2) FROM ev
         WHERE picked IS NOT NULL AND done IS NOT NULL AND done >= picked),
       (SELECT round(sum(total_duration_minutes), 2) FROM analytics.mart_delivery_daily);

-- Why pairs are missing (one delivery can lack both times)
SELECT count(*) FILTER (WHERE picked IS NULL)                   AS no_pickup,
       count(*) FILTER (WHERE done IS NULL)                     AS no_delivered,
       count(*) FILTER (WHERE picked IS NULL AND done IS NULL)  AS no_both,
       count(*) FILTER (WHERE done < picked)                    AS delivered_before_pickup
FROM (SELECT delivery_id,
             min(occurred_at) FILTER (WHERE event_type = 'courier_picked_up') AS picked,
             max(occurred_at) FILTER (WHERE event_type = 'delivered')         AS done
      FROM validated.delivery_events GROUP BY delivery_id) x;

-- Mart rows where nothing is measured: average must be NULL, total 0
SELECT count(*) AS rows_without_measurement,
       count(*) FILTER (WHERE avg_duration_minutes IS NULL AND total_duration_minutes = 0) AS null_avg_zero_total
FROM analytics.mart_delivery_daily WHERE measured_count = 0;
