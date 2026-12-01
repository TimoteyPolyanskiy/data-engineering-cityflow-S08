-- grain: one accepted order item (one row per order_item_id)
SELECT order_item_id, order_id, product_key,
       quantity, unit_price, line_total, currency
FROM {{ source('warehouse', 'fact_order_items') }}
