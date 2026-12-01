-- Lab 5 evidence: run journal, balance, quarantine, keys, money by currency, business fingerprint of validated.
-- Read-only. Run: docker compose exec -T postgres psql -U cityflow_user -d cityflow_s08 < sql/lab05/01_check_validated.sql
\pset footer off

\echo '== 1. Run journal (oldest first)'
SELECT r.run_id, r.scope, r.status, r.error_code, r.reference_time::date AS ref_date,
       (SELECT count(*) FROM quality.row_decisions d WHERE d.run_id = r.run_id) AS decisions,
       (SELECT count(*) FROM quarantine.records q WHERE q.run_id = r.run_id) AS quarantined
FROM quality.runs r
ORDER BY r.started_at;

\echo '== 2. Balance of the published run: input (from manifest) = accepted + rejected + duplicate'
WITH run AS (
  SELECT run_id, source_manifest->'files' AS f FROM quality.runs
  WHERE run_id = (SELECT quality_run_id FROM validated.orders LIMIT 1)
), d AS (
  SELECT CASE WHEN source_name IN ('core_orders','api_orders') THEN 'orders'
              WHEN source_name = 'core_order_items' THEN 'items' ELSE 'events' END AS entity, decision
  FROM quality.row_decisions WHERE run_id = (SELECT run_id FROM run)
), m AS (
  SELECT 'orders' AS entity, (f->'core_orders.json'->>'rows')::int + (f->'api_orders.json'->>'rows')::int AS manifest_rows FROM run
  UNION ALL SELECT 'items', (f->'core_order_items.json'->>'rows')::int FROM run
  UNION ALL SELECT 'events', (f->'events.json'->>'rows')::int FROM run
)
SELECT entity, m.manifest_rows AS input,
       count(*) FILTER (WHERE decision = 'accepted') AS accepted,
       count(*) FILTER (WHERE decision = 'rejected') AS rejected,
       count(*) FILTER (WHERE decision = 'duplicate') AS duplicate,
       m.manifest_rows = count(*) AS balanced
FROM d JOIN m USING (entity) GROUP BY entity, m.manifest_rows ORDER BY entity;

\echo '== 3. Quarantine = rejected for every run that stored decisions'
SELECT r.run_id, r.scope,
       count(d.*) FILTER (WHERE d.decision = 'rejected') AS rejected,
       (SELECT count(*) FROM quarantine.records q WHERE q.run_id = r.run_id) AS quarantined
FROM quality.runs r JOIN quality.row_decisions d USING (run_id)
GROUP BY r.run_id, r.scope, r.started_at ORDER BY r.started_at;

\echo '== 4. validated: rows, one quality_run_id per table, children of rejected/missing orders'
SELECT 'orders' AS table_name, count(*) AS rows, count(DISTINCT quality_run_id) AS run_ids FROM validated.orders
UNION ALL SELECT 'order_items', count(*), count(DISTINCT quality_run_id) FROM validated.order_items
UNION ALL SELECT 'delivery_events', count(*), count(DISTINCT quality_run_id) FROM validated.delivery_events;
SELECT
  (SELECT count(*) FROM validated.order_items i
     JOIN quality.row_decisions d ON d.run_id = i.quality_run_id AND d.business_key = i.order_id
      AND d.source_name IN ('core_orders','api_orders') AND d.decision = 'rejected') AS items_of_rejected_orders,
  (SELECT count(*) FROM validated.delivery_events e
     JOIN quality.row_decisions d ON d.run_id = e.quality_run_id AND d.business_key = e.order_id
      AND d.source_name IN ('core_orders','api_orders') AND d.decision = 'rejected') AS events_of_rejected_orders,
  (SELECT count(*) FROM validated.delivery_events e
     WHERE NOT EXISTS (SELECT 1 FROM validated.orders o WHERE o.order_id = e.order_id)) AS events_without_order;

\echo '== 5. Money by currency: validated.orders vs accepted source orders (core + lab 4 slice)'
WITH accepted AS (
  SELECT business_key FROM quality.row_decisions
  WHERE run_id = (SELECT quality_run_id FROM validated.orders LIMIT 1)
    AND source_name IN ('core_orders','api_orders') AND decision = 'accepted'
), src AS (
  SELECT o.currency, o.total_amount FROM core.orders o JOIN accepted a ON a.business_key = o.order_id
  UNION ALL
  SELECT s.payload->>'currency', (s.payload->>'total_amount')::numeric(12,2)
  FROM lab04_stg.orders s JOIN accepted a ON a.business_key = s.order_id
  WHERE s.student_id = 'S08' AND NOT EXISTS (SELECT 1 FROM core.orders c WHERE c.order_id = s.order_id)
), v AS (SELECT currency, sum(total_amount) AS validated_sum, count(*) AS n FROM validated.orders GROUP BY currency)
SELECT v.currency, v.n AS orders, v.validated_sum, s.source_sum, v.validated_sum = s.source_sum AS equal
FROM v JOIN (SELECT currency, sum(total_amount) AS source_sum FROM src GROUP BY currency) s USING (currency)
ORDER BY v.currency;

\echo '== 6. Business fingerprint of validated (quality_run_id excluded): equal after every rerun'
SELECT 'orders' AS table_name,
       md5(string_agg(concat_ws('|', order_id, customer_id, merchant_id, created_at, order_status, currency,
                                subtotal_amount, delivery_fee, discount_amount, total_amount), ',' ORDER BY order_id)) AS md5
FROM validated.orders
UNION ALL
SELECT 'order_items',
       md5(string_agg(concat_ws('|', order_item_id, order_id, product_id, quantity, unit_price, line_discount,
                                line_total, currency), ',' ORDER BY order_item_id))
FROM validated.order_items
UNION ALL
SELECT 'delivery_events',
       md5(string_agg(concat_ws('|', event_id, delivery_id, order_id, event_type, occurred_at, available_at,
                                courier_id, service_zone_id, payload_version, payload::text), ',' ORDER BY event_id))
FROM validated.delivery_events
ORDER BY table_name;
SELECT DISTINCT quality_run_id AS validated_quality_run_id FROM validated.orders;
