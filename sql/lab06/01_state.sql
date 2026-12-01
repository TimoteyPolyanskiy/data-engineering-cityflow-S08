-- Lab 6: state snapshot of dwh (read-only). Compare the output before/after delta and after repeats.
\pset footer off
\echo '== counts'
SELECT (SELECT count(*) FROM dwh.fact_orders) AS fact_orders,
       (SELECT count(*) FROM dwh.fact_order_items) AS fact_order_items,
       (SELECT count(*) FROM dwh.dim_customer) AS customer_versions,
       (SELECT count(*) FROM dwh.dim_customer WHERE is_current) AS current_customers,
       (SELECT count(*) FROM dwh.dim_merchant) AS merchants,
       (SELECT count(*) FROM dwh.dim_product) AS products,
       (SELECT count(*) FROM dwh.dim_date) AS dates,
       (SELECT min(date_key) || '..' || max(date_key) FROM dwh.dim_date) AS date_range;
\echo '== sums by currency (two separate measures)'
SELECT 'fact_orders.total_amount' AS measure, currency, count(*) AS rows, sum(total_amount) AS amount
FROM dwh.fact_orders GROUP BY currency
UNION ALL
SELECT 'fact_order_items.line_total', currency, count(*), sum(line_total)
FROM dwh.fact_order_items GROUP BY currency
ORDER BY 1, 2;
\echo '== business key -> surrogate key mappings and fact fingerprints (md5)'
SELECT 'customer (id, valid_from) -> key' AS what,
       md5(string_agg(customer_id || '|' || valid_from || '|' || customer_key, ',' ORDER BY customer_id, valid_from)) AS md5
FROM dwh.dim_customer
UNION ALL SELECT 'merchant id -> key', md5(string_agg(merchant_id || '|' || merchant_key, ',' ORDER BY merchant_id)) FROM dwh.dim_merchant
UNION ALL SELECT 'product id -> key', md5(string_agg(product_id || '|' || product_key, ',' ORDER BY product_id)) FROM dwh.dim_product
UNION ALL SELECT 'product attributes', md5(string_agg(concat_ws('|', product_id, unit_price_uah, is_active, source_version_at), ',' ORDER BY product_id)) FROM dwh.dim_product
UNION ALL SELECT 'fact_orders (all columns)', md5(string_agg(concat_ws('|', order_id, customer_key, merchant_key, date_key, created_at, order_status, currency, subtotal_amount, delivery_fee, discount_amount, total_amount, warehouse_modified_at), ',' ORDER BY order_id)) FROM dwh.fact_orders
UNION ALL SELECT 'fact_order_items (all columns)', md5(string_agg(concat_ws('|', order_item_id, order_id, customer_key, merchant_key, product_key, date_key, quantity, unit_price, line_discount, line_total, currency), ',' ORDER BY order_item_id)) FROM dwh.fact_order_items;
\echo '== warehouse_modified_at of facts'
SELECT warehouse_modified_at, count(*) AS fact_orders FROM dwh.fact_orders GROUP BY 1 ORDER BY 1;
