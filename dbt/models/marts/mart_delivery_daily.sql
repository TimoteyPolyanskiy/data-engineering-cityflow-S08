-- grain: report_date (order creation day, Europe/Kyiv) x merchant_key x currency;
-- orders of all statuses that have a known delivery_id.
WITH deliveries AS (
    SELECT (o.created_at AT TIME ZONE 'Europe/Kyiv')::date AS report_date,
           o.merchant_key, o.currency,
           t.delivery_id, t.duration_minutes, t.has_valid_duration
    FROM {{ ref('int_delivery_times') }} t
    JOIN {{ ref('int_orders') }} o ON o.order_id = t.order_id
), daily AS (
    SELECT report_date, merchant_key, currency,
           COUNT(*)                                           AS delivery_count,
           COUNT(*) FILTER (WHERE has_valid_duration)         AS measured_count,
           COUNT(*) FILTER (WHERE NOT has_valid_duration)     AS missing_duration_count,
           COALESCE(SUM(duration_minutes) FILTER (WHERE has_valid_duration), 0)
                                                              AS total_duration_minutes
    FROM deliveries
    GROUP BY report_date, merchant_key, currency
)
SELECT d.report_date, d.merchant_key, m.merchant_name, d.currency,
       d.delivery_count, d.measured_count, d.missing_duration_count,
       d.total_duration_minutes,
       CASE WHEN d.measured_count > 0
            THEN d.total_duration_minutes / d.measured_count
       END AS avg_duration_minutes
FROM daily d
LEFT JOIN {{ source('warehouse', 'dim_merchant') }} m ON m.merchant_key = d.merchant_key
