-- Lab 6: reconciliation table as CSV -> docs/lab06/reconciliation.csv
-- docker compose exec -T postgres psql -q -U cityflow_user -d cityflow_s08 < sql/lab06/04_reconciliation_csv.sql > docs/lab06/reconciliation.csv
COPY (
  SELECT 'keys' AS section, check_name AS item, NULL::text AS currency, NULL::numeric AS source_value,
         NULL::numeric AS dwh_value, rows AS difference
  FROM (SELECT 'orders: validated EXCEPT ALL dwh' AS check_name, count(*) AS rows
        FROM (SELECT order_id FROM validated.orders EXCEPT ALL SELECT order_id FROM dwh.fact_orders) x
        UNION ALL SELECT 'orders: dwh EXCEPT ALL validated', count(*)
        FROM (SELECT order_id FROM dwh.fact_orders EXCEPT ALL SELECT order_id FROM validated.orders) x
        UNION ALL SELECT 'items: validated EXCEPT ALL dwh', count(*)
        FROM (SELECT order_item_id FROM validated.order_items EXCEPT ALL SELECT order_item_id FROM dwh.fact_order_items) x
        UNION ALL SELECT 'items: dwh EXCEPT ALL validated', count(*)
        FROM (SELECT order_item_id FROM dwh.fact_order_items EXCEPT ALL SELECT order_item_id FROM validated.order_items) x) k
  UNION ALL
  SELECT 'counts', t, NULL, s, d, d - s
  FROM (VALUES ('orders', (SELECT count(*) FROM validated.orders), (SELECT count(*) FROM dwh.fact_orders)),
               ('order_items', (SELECT count(*) FROM validated.order_items), (SELECT count(*) FROM dwh.fact_order_items))) v(t, s, d)
  UNION ALL
  SELECT 'sums', 'orders.total_amount', currency, s.a, w.a, w.a - s.a
  FROM (SELECT currency, sum(total_amount) a FROM validated.orders GROUP BY 1) s
  JOIN (SELECT currency, sum(total_amount) a FROM dwh.fact_orders GROUP BY 1) w USING (currency)
  UNION ALL
  SELECT 'sums', 'order_items.line_total', currency, s.a, w.a, w.a - s.a
  FROM (SELECT currency, sum(line_total) a FROM validated.order_items GROUP BY 1) s
  JOIN (SELECT currency, sum(line_total) a FROM dwh.fact_order_items GROUP BY 1) w USING (currency)
  ORDER BY 1, 2, 3
) TO STDOUT WITH (FORMAT csv, HEADER);
