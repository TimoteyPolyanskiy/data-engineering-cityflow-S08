-- Joining items must not multiply orders, and known_units must equal the accepted
-- item quantities of the selected (delivered) orders, per currency.
WITH expected AS (
    SELECT o.currency,
           COUNT(DISTINCT o.order_id)    AS order_count,
           COALESCE(SUM(i.quantity), 0)  AS known_units
    FROM {{ ref('int_orders') }} o
    LEFT JOIN {{ ref('stg_items') }} i ON i.order_id = o.order_id
    WHERE o.order_status = 'delivered'
    GROUP BY o.currency
), mart AS (
    SELECT currency, SUM(order_count) AS order_count, SUM(known_units) AS known_units
    FROM {{ ref('mart_orders_daily') }}
    GROUP BY currency
)
SELECT COALESCE(e.currency, m.currency) AS currency,
       e.order_count AS expected_orders, m.order_count AS mart_orders,
       e.known_units AS expected_units, m.known_units AS mart_units
FROM expected e
FULL JOIN mart m ON m.currency = e.currency
WHERE e.order_count IS DISTINCT FROM m.order_count
   OR e.known_units IS DISTINCT FROM m.known_units
