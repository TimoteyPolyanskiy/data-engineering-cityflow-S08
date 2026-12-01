-- Lab 6: staging tables for the dimension change files (lab06/changes/SXX/*.csv).
-- Rows are kept as read from the CSV (text) plus file checksum and row number; dimensions are changed
-- only by `python -m pipeline warehouse --changes ...`. core, validated and dwh dimensions are not touched here.
CREATE SCHEMA IF NOT EXISTS lab06_input;

CREATE TABLE IF NOT EXISTS lab06_input.customers_delta (
    file_sha256 text NOT NULL,
    source_row_no integer NOT NULL CHECK (source_row_no > 0),
    customer_id text NOT NULL,
    full_name text,
    city text,
    updated_at text NOT NULL,
    change_type text,
    loaded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (file_sha256, source_row_no)
);

CREATE TABLE IF NOT EXISTS lab06_input.products_delta (
    file_sha256 text NOT NULL,
    source_row_no integer NOT NULL CHECK (source_row_no > 0),
    product_id text NOT NULL,
    merchant_id text,
    product_name text,
    unit_price_uah text NOT NULL,
    is_active text NOT NULL,
    updated_at text NOT NULL,
    change_type text,
    loaded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (file_sha256, source_row_no)
);
