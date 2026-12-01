"""PostgreSQL side of the quality stage: run journal, decisions, quarantine, validated snapshot.

Connection string comes only from the DATABASE_URL environment variable and is never printed.
"""

from __future__ import annotations

import json
from decimal import Decimal

import psycopg
from psycopg.types.json import Jsonb

from .rules import Result, Row, parse_money, parse_time


class InjectedFailure(RuntimeError):
    """Raised on purpose right before COMMIT to prove the rollback (--fail-before-commit)."""


def _json(value) -> Jsonb:
    return Jsonb(value, dumps=lambda v: json.dumps(v, ensure_ascii=False, default=str))


def register_running(conn: psycopg.Connection, run_id, student_id: str, scope: str,
                     reference_time, contract_version: str, manifest: dict) -> None:
    """Separate committed statement: the attempt is visible even if everything later fails."""
    with conn.transaction():
        conn.execute(
            "INSERT INTO quality.runs (run_id, student_id, scope, reference_time, contract_version,"
            " status, source_manifest) VALUES (%s, %s, %s, %s, %s, 'RUNNING', %s)",
            (run_id, student_id, scope, reference_time, contract_version, _json(manifest)),
        )


def _write_rule_results(conn, run_id, rule_results: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO quality.rule_results (run_id, rule_id, severity, failed_count, details)"
            " VALUES (%s, %s, %s, %s, %s)",
            [(run_id, r["rule_id"], r["severity"], r["failed_count"], _json(r["details"])) for r in rule_results],
        )


def finish_blocked(conn, run_id, error_code: str, rule_results: list[dict]) -> None:
    """BLOCKED: journal and diagnostics only; validated is not touched."""
    with conn.transaction():
        _write_rule_results(conn, run_id, rule_results)
        conn.execute(
            "UPDATE quality.runs SET status = 'BLOCKED', error_code = %s, finished_at = clock_timestamp()"
            " WHERE run_id = %s",
            (error_code, run_id),
        )


def mark_failed(conn, run_id, error_code: str) -> None:
    """Called after a rollback, in its own transaction."""
    with conn.transaction():
        conn.execute(
            "UPDATE quality.runs SET status = 'FAILED', error_code = %s, finished_at = clock_timestamp()"
            " WHERE run_id = %s AND status = 'RUNNING'",
            (error_code, run_id),
        )


def _order_values(row: Row, run_id):
    p = row.payload
    return (p["order_id"], p["customer_id"], p["merchant_id"], parse_time(p["created_at"]), p["order_status"],
            p["currency"], parse_money(p["subtotal_amount"]), parse_money(p["delivery_fee"]),
            parse_money(p["discount_amount"]), parse_money(p["total_amount"]), run_id)


def _item_values(row: Row, run_id):
    p = row.payload
    return (p["order_item_id"], p["order_id"], p["product_id"], p["quantity"], parse_money(p["unit_price"]),
            parse_money(p["line_discount"]), parse_money(p["line_total"]), p["currency"], run_id)


def _event_values(row: Row, run_id):
    p = row.payload
    payload = {k: v for k, v in p.items() if k != "_source_key"}  # export helper field, not source data
    return (p["event_id"], p["delivery_id"], p["order_id"], p["event_type"], parse_time(p["occurred_at"]),
            parse_time(p["available_at"]), p.get("courier_id"), p.get("service_zone_id"), p["payload_version"],
            json.dumps(payload, ensure_ascii=False, default=str), run_id)


def save_and_publish(conn, run_id, result: Result, publish: bool, fail_before_commit: bool = False) -> dict:
    """One transaction: decisions, quarantine, rule results, (project scope) validated replace, final status.

    Returns validated sums by currency read inside the transaction (empty when not publishing).
    """
    validated_sums: dict[str, Decimal] = {}
    with conn.transaction():
        with conn.cursor() as cur:
            with cur.copy("COPY quality.row_decisions (run_id, source_name, source_row_no, business_key,"
                          " decision, reason_codes) FROM STDIN") as copy:
                for r in result.rows:
                    copy.write_row((run_id, r.source_name, r.source_row_no, r.key, r.decision,
                                    json.dumps(r.reasons)))
            with cur.copy("COPY quarantine.records (run_id, source_name, source_row_no, payload, reason_codes)"
                          " FROM STDIN") as copy:
                for r in result.rows:
                    if r.decision == "rejected":
                        copy.write_row((run_id, r.source_name, r.source_row_no,
                                        json.dumps(r.payload, ensure_ascii=False, default=str),
                                        json.dumps(r.reasons)))
        _write_rule_results(conn, run_id, result.rule_results)

        if publish:
            accepted = {e: [r for r in result.rows if r.entity == e and r.decision == "accepted"]
                        for e in ("orders", "items", "events")}
            # children first, no TRUNCATE ... CASCADE; quality and quarantine history stays
            conn.execute("DELETE FROM validated.delivery_events")
            conn.execute("DELETE FROM validated.order_items")
            conn.execute("DELETE FROM validated.orders")
            with conn.cursor() as cur:
                with cur.copy("COPY validated.orders (order_id, customer_id, merchant_id, created_at, order_status,"
                              " currency, subtotal_amount, delivery_fee, discount_amount, total_amount,"
                              " quality_run_id) FROM STDIN") as copy:
                    for r in accepted["orders"]:
                        copy.write_row(_order_values(r, run_id))
                with cur.copy("COPY validated.order_items (order_item_id, order_id, product_id, quantity,"
                              " unit_price, line_discount, line_total, currency, quality_run_id) FROM STDIN") as copy:
                    for r in accepted["items"]:
                        copy.write_row(_item_values(r, run_id))
                with cur.copy("COPY validated.delivery_events (event_id, delivery_id, order_id, event_type,"
                              " occurred_at, available_at, courier_id, service_zone_id, payload_version, payload,"
                              " quality_run_id) FROM STDIN") as copy:
                    for r in accepted["events"]:
                        copy.write_row(_event_values(r, run_id))
            for currency, total in conn.execute(
                    "SELECT currency, sum(total_amount) FROM validated.orders GROUP BY currency ORDER BY currency"):
                validated_sums[currency] = total
            if validated_sums != result.accepted_sums:
                raise RuntimeError("SUM_MISMATCH: validated.orders differs from accepted orders")

        conn.execute(
            "UPDATE quality.runs SET status = %s, error_code = NULL, finished_at = clock_timestamp()"
            " WHERE run_id = %s",
            (result.status, run_id),
        )
        if fail_before_commit:
            raise InjectedFailure("INJECTED_BEFORE_COMMIT")
    return validated_sums
