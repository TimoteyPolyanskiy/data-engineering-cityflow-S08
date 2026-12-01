-- measured + missing = delivery_count in every row, and the mart counts every
-- known delivery_id exactly once.
SELECT 'row_balance' AS check_name, report_date::text AS detail,
       delivery_count, measured_count + missing_duration_count AS other_count
FROM {{ ref('mart_delivery_daily') }}
WHERE measured_count + missing_duration_count <> delivery_count
UNION ALL
SELECT 'all_deliveries', NULL,
       (SELECT SUM(delivery_count) FROM {{ ref('mart_delivery_daily') }}),
       (SELECT COUNT(DISTINCT delivery_id) FROM {{ ref('stg_events') }})
WHERE (SELECT SUM(delivery_count) FROM {{ ref('mart_delivery_daily') }})
      IS DISTINCT FROM (SELECT COUNT(DISTINCT delivery_id) FROM {{ ref('stg_events') }})
