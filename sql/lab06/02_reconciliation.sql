-- Lab 6: reconciliation validated -> dwh (read-only). Keys in both directions with EXCEPT ALL; sums per currency.
\pset footer off
\echo '== keys: EXCEPT ALL in both directions (all must be 0)'
SELECT 'orders: validated EXCEPT ALL dwh' AS check_name, count(*) AS rows FROM (SELECT order_id FROM validated.orders EXCEPT ALL SELECT order_id FROM dwh.fact_orders) x
UNION ALL SELECT 'orders: dwh EXCEPT ALL validated', count(*) FROM (SELECT order_id FROM dwh.fact_orders EXCEPT ALL SELECT order_id FROM validated.orders) x
UNION ALL SELECT 'items: validated EXCEPT ALL dwh', count(*) FROM (SELECT order_item_id FROM validated.order_items EXCEPT ALL SELECT order_item_id FROM dwh.fact_order_items) x
UNION ALL SELECT 'items: dwh EXCEPT ALL validated', count(*) FROM (SELECT order_item_id FROM dwh.fact_order_items EXCEPT ALL SELECT order_item_id FROM validated.order_items) x;
\echo '== counts'
SELECT (SELECT count(*) FROM validated.orders) AS validated_orders, (SELECT count(*) FROM dwh.fact_orders) AS fact_orders,
       (SELECT count(*) FROM validated.order_items) AS validated_items, (SELECT count(*) FROM dwh.fact_order_items) AS fact_items,
       (SELECT count(*) FROM dwh.fact_orders f WHERE NOT EXISTS (SELECT 1 FROM dwh.fact_order_items i WHERE i.order_id = f.order_id)) AS orders_without_items;
\echo '== sums per currency: total_amount and line_total are reconciled separately'
SELECT 'orders.total_amount' AS measure, currency, s.amount AS validated, w.amount AS dwh, w.amount - s.amount AS diff
FROM (SELECT currency, sum(total_amount) amount FROM validated.orders GROUP BY 1) s
FULL JOIN (SELECT currency, sum(total_amount) amount FROM dwh.fact_orders GROUP BY 1) w USING (currency)
UNION ALL
SELECT 'order_items.line_total', currency, s.amount, w.amount, w.amount - s.amount
FROM (SELECT currency, sum(line_total) amount FROM validated.order_items GROUP BY 1) s
FULL JOIN (SELECT currency, sum(line_total) amount FROM dwh.fact_order_items GROUP BY 1) w USING (currency)
ORDER BY 1, 2;
\echo '== every fact has exactly one customer version valid at created_at'
SELECT count(*) AS orders_checked,
       count(*) FILTER (WHERE (SELECT count(*) FROM dwh.dim_customer c WHERE c.customer_id = d.customer_id
                                 AND f.created_at >= c.valid_from AND f.created_at < COALESCE(c.valid_to, 'infinity'::timestamptz)) <> 1) AS not_exactly_one
FROM dwh.fact_orders f JOIN dwh.dim_customer d USING (customer_key);
