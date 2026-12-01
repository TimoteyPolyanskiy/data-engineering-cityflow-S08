-- Lab 6: SCD evidence (read-only): Type 1 product, Type 2 customer history, three boundary moments via VALUES.
\pset footer off
\echo '== Type 1: products S08-P000011 (price) and S08-P000087 (price + is_active) from products_delta'
SELECT product_key, product_id, product_name, unit_price_uah, is_active, source_version_at
FROM dwh.dim_product WHERE product_id IN ('S08-P000011', 'S08-P000087') ORDER BY product_id;
\echo '== historical sales of S08-P000011 keep their own unit_price / line_total'
SELECT count(*) AS items, min(unit_price) AS min_unit_price, max(unit_price) AS max_unit_price, sum(line_total) AS line_total_uah
FROM dwh.fact_order_items i JOIN dwh.dim_product p USING (product_key)
WHERE p.product_id = 'S08-P000011';
\echo '== Type 2: history of customer S08-C000515'
SELECT customer_key, customer_id, city, valid_from, valid_to, is_current
FROM dwh.dim_customer WHERE customer_id = 'S08-C000515' ORDER BY valid_from;
\echo '== three boundary moments (SELECT with VALUES, no invented orders)'
SELECT m.moment, m.ts, m.expected, c.city AS found_city,
       CASE WHEN c.valid_to IS NULL THEN 'new' ELSE 'old' END AS found_version,
       (CASE WHEN c.valid_to IS NULL THEN 'new' ELSE 'old' END) = m.expected AS ok
FROM (VALUES ('updated_at - 1 microsecond', timestamptz '2026-09-24 09:59:59.999999+00', 'old'),
             ('exactly updated_at',         timestamptz '2026-09-24 10:00:00+00',        'new'),
             ('later than updated_at',      timestamptz '2026-10-01 12:00:00+00',        'new')) AS m(moment, ts, expected)
LEFT JOIN dwh.dim_customer c
  ON c.customer_id = 'S08-C000515' AND m.ts >= c.valid_from AND m.ts < COALESCE(c.valid_to, 'infinity'::timestamptz)
ORDER BY m.ts;
\echo '== customers with more than one version'
SELECT customer_id, count(*) AS versions, string_agg(coalesce(city, 'NULL'), ' -> ' ORDER BY valid_from) AS cities,
       max(valid_from) FILTER (WHERE is_current) AS current_since
FROM dwh.dim_customer GROUP BY customer_id HAVING count(*) > 1 ORDER BY customer_id;
\echo '== orders of these customers after the change (facts that would use the new version)'
SELECT count(*) AS orders_after_change
FROM dwh.fact_orders f JOIN dwh.dim_customer c USING (customer_key)
WHERE c.valid_from > '-infinity';
