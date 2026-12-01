-- Lab 5 evidence: one quarantined record per reason set, with the original payload. Read-only.
\pset footer off
\echo '== Quarantine examples of the latest test run (mixed fixture) and the latest project run'
WITH runs AS (
  (SELECT run_id, scope FROM quality.runs
    WHERE scope = 'test' AND source_manifest->>'fixture' = 'mixed.json' AND status <> 'FAILED'
    ORDER BY started_at DESC LIMIT 1)
  UNION ALL
  (SELECT run_id, scope FROM quality.runs WHERE scope = 'project' AND status IN ('PASS','WARN')
    ORDER BY started_at DESC LIMIT 1)
), ranked AS (
  SELECT r.scope, q.source_name, q.source_row_no, q.reason_codes, q.payload,
         row_number() OVER (PARTITION BY r.scope, q.reason_codes ORDER BY q.source_row_no) AS n,
         count(*) OVER (PARTITION BY r.scope, q.reason_codes) AS rows_with_same_reasons
  FROM runs r JOIN quarantine.records q USING (run_id)
)
SELECT scope, source_name, source_row_no, reason_codes, rows_with_same_reasons,
       jsonb_build_object('event_id', payload->'event_id', 'order_id', payload->'order_id',
                          'event_type', payload->'event_type', 'occurred_at', payload->'occurred_at',
                          'payload_version', payload->'payload_version', 'courier_id', payload->'courier_id') AS payload_excerpt
FROM ranked WHERE n = 1
ORDER BY scope DESC, rows_with_same_reasons DESC, source_row_no;
