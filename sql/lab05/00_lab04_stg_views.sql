-- Lab 5 reads lab 4 results through lab04_stg.orders / lab04_stg.delivery_events
-- (names used by lab05/export_sources.py). My lab 4 kit stored them in stg.lab04_records,
-- so these read-only views expose the same rows under the expected names.
-- Nothing in core, stg or audit is changed.
CREATE SCHEMA IF NOT EXISTS lab04_stg;

CREATE OR REPLACE VIEW lab04_stg.orders AS
SELECT student_id, record_key AS order_id, payload
FROM stg.lab04_records
WHERE source = 'orders';

CREATE OR REPLACE VIEW lab04_stg.delivery_events AS
SELECT student_id, record_key AS event_id, payload
FROM stg.lab04_records
WHERE source = 'delivery_events';

SELECT 'lab04_stg.orders' AS view_name, count(*) AS row_count FROM lab04_stg.orders WHERE student_id = 'S08'
UNION ALL
SELECT 'lab04_stg.delivery_events', count(*) FROM lab04_stg.delivery_events WHERE student_id = 'S08';
