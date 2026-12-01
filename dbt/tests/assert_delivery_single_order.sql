-- Every delivery_id belongs to exactly one order_id.
SELECT delivery_id, COUNT(DISTINCT order_id) AS orders
FROM {{ ref('stg_events') }}
GROUP BY delivery_id
HAVING COUNT(DISTINCT order_id) > 1
