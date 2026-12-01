-- grain: one order that has at least one accepted item (order_id)
SELECT order_id,
       SUM(quantity) AS known_units,
       COUNT(*)      AS item_count
FROM {{ ref('stg_items') }}
GROUP BY order_id
