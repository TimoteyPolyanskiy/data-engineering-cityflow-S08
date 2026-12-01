-- One row per report_date x merchant_key x currency in mart_orders_daily.
SELECT report_date, merchant_key, currency, COUNT(*) AS copies
FROM {{ ref('mart_orders_daily') }}
GROUP BY report_date, merchant_key, currency
HAVING COUNT(*) > 1
