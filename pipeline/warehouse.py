"""Lab 6: load the CityFlow warehouse (dwh) from core dimensions and validated facts.

One run = one transaction:
  1. baseline dimensions: add missing business keys only (never overwrite attributes from core);
  2. optional delta (--changes DIR): SCD Type 1 for products, SCD Type 2 for customer city;
  3. calendar dates for all accepted orders (Europe/Kyiv);
  4. stop if an already loaded order / item disappeared from validated;
  5. map business keys -> surrogate keys (customer version by created_at), stop on a missing or ambiguous match;
  6. UPSERT facts; warehouse_modified_at changes only when business fields or keys change;
  7. reconciliation (keys both ways, sums by currency); any mismatch rolls everything back.
The planning of SCD changes is pure Python (plan_type1 / plan_type2) and is tested without a database.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .rules import parse_money, parse_time


class WarehouseError(RuntimeError):
    """Stops the load; the transaction is rolled back."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


# ---------- pure part: read and plan changes ----------

@dataclass
class CustomerChange:
    row_no: int
    customer_id: str
    full_name: str
    city: str | None
    updated_at: datetime


@dataclass
class ProductChange:
    row_no: int
    product_id: str
    unit_price_uah: Decimal
    is_active: bool
    updated_at: datetime


@dataclass
class Version:
    customer_key: int | None
    city: str | None
    full_name: str
    valid_from: datetime | None  # None = -infinity
    valid_to: datetime | None = None  # None = open (current)


@dataclass
class Plan:
    actions: list[tuple] = field(default_factory=list)
    outcomes: list[tuple[int, str, str]] = field(default_factory=list)  # (row_no, business key, outcome)

    def count(self, outcome: str) -> int:
        return sum(o == outcome for _, _, o in self.outcomes)


def read_delta(path: Path) -> tuple[str, list[dict]]:
    body = Path(path).read_bytes()
    rows = list(csv.DictReader(body.decode("utf-8-sig").splitlines()))
    return hashlib.sha256(body).hexdigest(), rows


def _time(value: str, where: str) -> datetime:
    parsed = parse_time(value)
    if parsed is None:
        raise WarehouseError("INVALID_DELTA", f"{where}: updated_at {value!r} has no offset or is not a timestamp")
    return parsed


def parse_customer_changes(rows: list[dict]) -> list[CustomerChange]:
    out = []
    for number, row in enumerate(rows, start=1):
        city = (row.get("city") or "").strip() or None  # unknown city stays NULL
        out.append(CustomerChange(number, row["customer_id"], row["full_name"], city,
                                  _time(row["updated_at"], f"customers_delta row {number}")))
    return out


def parse_product_changes(rows: list[dict]) -> list[ProductChange]:
    out = []
    for number, row in enumerate(rows, start=1):
        price = parse_money(row["unit_price_uah"])
        active = {"true": True, "false": False}.get(row["is_active"].strip().lower())
        if price is None or price < 0 or active is None:
            raise WarehouseError("INVALID_DELTA", f"products_delta row {number}: price or is_active")
        out.append(ProductChange(number, row["product_id"], price, active,
                                 _time(row["updated_at"], f"products_delta row {number}")))
    return out


def _before(a: datetime | None, b: datetime | None) -> bool:
    """a < b where None means -infinity."""
    if a is None:
        return b is not None
    return b is not None and a < b


def plan_type2(versions: dict[str, list[Version]], changes: list[CustomerChange]) -> Plan:
    """SCD Type 2 on city. Changes are applied in updated_at order; an unchanged city creates no version."""
    state = {k: [Version(**vars(v)) for v in vs] for k, vs in versions.items()}
    plan = Plan()
    for ch in sorted(changes, key=lambda c: (c.updated_at, c.row_no)):
        history = state.get(ch.customer_id)
        if not history:
            plan.outcomes.append((ch.row_no, ch.customer_id, "UNKNOWN_ID"))
            continue
        same_start = [v for v in history if v.valid_from == ch.updated_at]
        if same_start:
            if same_start[0].city != ch.city:
                raise WarehouseError("SCD2_CONFLICT", f"{ch.customer_id} valid_from {ch.updated_at.isoformat()}")
            plan.outcomes.append((ch.row_no, ch.customer_id, "REPEAT"))
            continue
        current = next(v for v in history if v.valid_to is None)
        if _before(ch.updated_at, current.valid_from):
            plan.outcomes.append((ch.row_no, ch.customer_id, "OUT_OF_ORDER"))
            continue
        if ch.city == current.city:
            plan.outcomes.append((ch.row_no, ch.customer_id, "UNCHANGED"))
            continue
        current.valid_to = ch.updated_at
        history.append(Version(None, ch.city, ch.full_name, ch.updated_at))
        plan.actions.append(("close", ch.customer_id, ch.updated_at))
        plan.actions.append(("insert", ch.customer_id, ch.full_name, ch.city, ch.updated_at))
        plan.outcomes.append((ch.row_no, ch.customer_id, "NEW_VERSION"))
    return plan


def plan_type1(products: dict[str, tuple[Decimal, bool, datetime | None]], changes: list[ProductChange]) -> Plan:
    """SCD Type 1 on price / is_active: only a newer source version overwrites the attributes."""
    state = dict(products)
    plan = Plan()
    for ch in sorted(changes, key=lambda c: (c.updated_at, c.row_no)):
        if ch.product_id not in state:
            plan.outcomes.append((ch.row_no, ch.product_id, "UNMATCHED"))
            continue
        price, active, version_at = state[ch.product_id]
        if version_at == ch.updated_at:
            if (price, active) != (ch.unit_price_uah, ch.is_active):
                raise WarehouseError("SCD1_CONFLICT", f"{ch.product_id} version {ch.updated_at.isoformat()}")
            plan.outcomes.append((ch.row_no, ch.product_id, "REPEAT"))
        elif _before(version_at, ch.updated_at):
            state[ch.product_id] = (ch.unit_price_uah, ch.is_active, ch.updated_at)
            plan.outcomes.append((ch.row_no, ch.product_id, "UPDATED"))
        else:
            plan.outcomes.append((ch.row_no, ch.product_id, "STALE"))
    for product_id, values in state.items():
        if values != products[product_id]:
            plan.actions.append(("update", product_id, *values))
    return plan


# ---------- database part ----------

def _one(conn, sql: str, params=()):
    return conn.execute(sql, params).fetchone()


def _load_baseline_dimensions(conn, student: str) -> dict:
    like = f"{student}-%"
    merchants = conn.execute(
        "INSERT INTO dwh.dim_merchant (merchant_id, merchant_name, city)"
        " SELECT merchant_id, merchant_name, NULLIF(btrim(city), '') FROM core.merchants WHERE merchant_id LIKE %s"
        " ON CONFLICT (merchant_id) DO NOTHING", (like,)).rowcount
    products = conn.execute(
        "INSERT INTO dwh.dim_product (product_id, merchant_id, product_name, unit_price_uah, is_active)"
        " SELECT product_id, merchant_id, product_name, unit_price_uah, is_active FROM core.products"
        " WHERE product_id LIKE %s ON CONFLICT (product_id) DO NOTHING", (like,)).rowcount
    customers = conn.execute(
        "INSERT INTO dwh.dim_customer (customer_id, full_name, city, valid_from, valid_to, is_current)"
        " SELECT c.customer_id, c.full_name, NULLIF(btrim(c.city), ''), '-infinity', NULL, true"
        " FROM core.customers c WHERE c.customer_id LIKE %s"
        " AND NOT EXISTS (SELECT 1 FROM dwh.dim_customer d WHERE d.customer_id = c.customer_id)", (like,)).rowcount
    return {"dim_merchant_inserted": merchants, "dim_product_inserted": products,
            "dim_customer_initial_inserted": customers}


def _stage_delta(conn, table: str, sha: str, rows: list[dict], columns: list[str]) -> None:
    """Keep the file rows in lab06_input; the same file (same SHA-256) is replaced, not duplicated."""
    conn.execute(f"DELETE FROM lab06_input.{table} WHERE file_sha256 = %s", (sha,))
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO lab06_input.{table} (file_sha256, source_row_no, {', '.join(columns)})"
            f" VALUES (%s, %s, {', '.join(['%s'] * len(columns))})",
            [(sha, n, *(row.get(c) for c in columns)) for n, row in enumerate(rows, start=1)])


def _apply_changes(conn, changes_dir: Path) -> dict:
    customers_sha, customer_rows = read_delta(changes_dir / "customers_delta.csv")
    products_sha, product_rows = read_delta(changes_dir / "products_delta.csv")
    _stage_delta(conn, "customers_delta", customers_sha, customer_rows,
                 ["customer_id", "full_name", "city", "updated_at", "change_type"])
    _stage_delta(conn, "products_delta", products_sha, product_rows,
                 ["product_id", "merchant_id", "product_name", "unit_price_uah", "is_active", "updated_at", "change_type"])

    # Type 1: products
    product_changes = parse_product_changes(product_rows)
    ids = sorted({c.product_id for c in product_changes})
    current = {
        r[0]: (r[1], r[2], r[3]) for r in conn.execute(
            "SELECT product_id, unit_price_uah, is_active,"
            " CASE WHEN isfinite(source_version_at) THEN source_version_at END"
            " FROM dwh.dim_product WHERE product_id = ANY(%s)", (ids,))
    }
    p_plan = plan_type1(current, product_changes)
    for _, product_id, price, active, version_at in p_plan.actions:
        conn.execute("UPDATE dwh.dim_product SET unit_price_uah = %s, is_active = %s, source_version_at = %s"
                     " WHERE product_id = %s", (price, active, version_at, product_id))

    # Type 2: customer city
    customer_changes = parse_customer_changes(customer_rows)
    ids = sorted({c.customer_id for c in customer_changes})
    versions: dict[str, list[Version]] = {}
    for key, cid, name, city, vf, vt in conn.execute(
            "SELECT customer_key, customer_id, full_name, city,"
            " CASE WHEN isfinite(valid_from) THEN valid_from END, valid_to"
            " FROM dwh.dim_customer WHERE customer_id = ANY(%s) ORDER BY customer_id, valid_from", (ids,)):
        versions.setdefault(cid, []).append(Version(key, city, name, vf, vt))
    c_plan = plan_type2(versions, customer_changes)
    for action in c_plan.actions:  # close the current version first, then insert the new one
        if action[0] == "close":
            conn.execute("UPDATE dwh.dim_customer SET valid_to = %s, is_current = false"
                         " WHERE customer_id = %s AND is_current", (action[2], action[1]))
        else:
            conn.execute("INSERT INTO dwh.dim_customer (customer_id, full_name, city, valid_from, valid_to, is_current)"
                         " VALUES (%s, %s, %s, %s, NULL, true)", action[1:])
    outcome_names = ("NEW_VERSION", "UNCHANGED", "REPEAT", "UNKNOWN_ID", "OUT_OF_ORDER")
    return {
        "customers_delta": {"sha256": customers_sha, "rows": len(customer_rows),
                            **{o.lower(): c_plan.count(o) for o in outcome_names},
                            "deferred": [(cid, o) for _, cid, o in c_plan.outcomes if o in ("UNKNOWN_ID", "OUT_OF_ORDER")]},
        "products_delta": {"sha256": products_sha, "rows": len(product_rows),
                           **{o.lower(): p_plan.count(o) for o in ("UPDATED", "REPEAT", "UNMATCHED", "STALE")},
                           "unmatched_ids": [pid for _, pid, o in p_plan.outcomes if o == "UNMATCHED"]},
    }


def _load_facts(conn) -> dict:
    conn.execute(
        "INSERT INTO dwh.dim_date (date_key, calendar_year, calendar_month, day_of_month)"
        " SELECT d::date, extract(year FROM d)::int, extract(month FROM d)::int, extract(day FROM d)::int"
        " FROM generate_series((SELECT min((created_at AT TIME ZONE 'Europe/Kyiv')::date) FROM validated.orders),"
        "                      (SELECT max((created_at AT TIME ZONE 'Europe/Kyiv')::date) FROM validated.orders),"
        "                      interval '1 day') AS d"
        " ON CONFLICT (date_key) DO NOTHING")

    # an accepted key must not silently disappear from a new full snapshot
    gone = _one(conn, "SELECT count(*), min(order_id) FROM dwh.fact_orders f"
                      " WHERE NOT EXISTS (SELECT 1 FROM validated.orders o WHERE o.order_id = f.order_id)")
    if gone[0]:
        raise WarehouseError("ORDER_DISAPPEARED", f"{gone[0]} order(s), e.g. {gone[1]}")
    gone = _one(conn, "SELECT count(*), min(order_item_id) FROM dwh.fact_order_items f"
                      " WHERE NOT EXISTS (SELECT 1 FROM validated.order_items i WHERE i.order_item_id = f.order_item_id)")
    if gone[0]:
        raise WarehouseError("ITEM_DISAPPEARED", f"{gone[0]} item(s), e.g. {gone[1]}")

    conn.execute("""
        CREATE TEMP TABLE wh_orders ON COMMIT DROP AS
        SELECT o.*, (o.created_at AT TIME ZONE 'Europe/Kyiv')::date AS date_key, m.merchant_key,
               cv.matches, cv.customer_key
        FROM validated.orders o
        LEFT JOIN dwh.dim_merchant m ON m.merchant_id = o.merchant_id
        LEFT JOIN LATERAL (
            SELECT count(*) AS matches, min(c.customer_key) AS customer_key FROM dwh.dim_customer c
            WHERE c.customer_id = o.customer_id
              AND o.created_at >= c.valid_from
              AND o.created_at < COALESCE(c.valid_to, 'infinity'::timestamptz)
        ) cv ON true""")
    bad = _one(conn, "SELECT count(*), min(order_id) FROM wh_orders WHERE matches <> 1 OR merchant_key IS NULL")
    if bad[0]:
        raise WarehouseError("DIMENSION_KEY_NOT_FOUND", f"{bad[0]} order(s) without exactly one customer version"
                                                       f" or merchant, e.g. {bad[1]}")

    flags = [r[0] for r in conn.execute("""
        INSERT INTO dwh.fact_orders AS f (order_id, customer_key, merchant_key, date_key, created_at, order_status,
            currency, subtotal_amount, delivery_fee, discount_amount, total_amount, warehouse_modified_at)
        SELECT order_id, customer_key, merchant_key, date_key, created_at, order_status, currency,
               subtotal_amount, delivery_fee, discount_amount, total_amount, now()
        FROM wh_orders
        ON CONFLICT (order_id) DO UPDATE SET
            customer_key = EXCLUDED.customer_key, merchant_key = EXCLUDED.merchant_key, date_key = EXCLUDED.date_key,
            created_at = EXCLUDED.created_at, order_status = EXCLUDED.order_status, currency = EXCLUDED.currency,
            subtotal_amount = EXCLUDED.subtotal_amount, delivery_fee = EXCLUDED.delivery_fee,
            discount_amount = EXCLUDED.discount_amount, total_amount = EXCLUDED.total_amount,
            warehouse_modified_at = EXCLUDED.warehouse_modified_at
        WHERE (f.customer_key, f.merchant_key, f.date_key, f.created_at, f.order_status, f.currency,
               f.subtotal_amount, f.delivery_fee, f.discount_amount, f.total_amount)
              IS DISTINCT FROM
              (EXCLUDED.customer_key, EXCLUDED.merchant_key, EXCLUDED.date_key, EXCLUDED.created_at,
               EXCLUDED.order_status, EXCLUDED.currency, EXCLUDED.subtotal_amount, EXCLUDED.delivery_fee,
               EXCLUDED.discount_amount, EXCLUDED.total_amount)
        RETURNING (xmax = 0)""")]
    stats = {"fact_orders_inserted": sum(flags), "fact_orders_updated": len(flags) - sum(flags)}

    conn.execute("""
        CREATE TEMP TABLE wh_items ON COMMIT DROP AS
        SELECT i.*, f.customer_key, f.merchant_key, f.date_key, p.product_key
        FROM validated.order_items i
        JOIN dwh.fact_orders f ON f.order_id = i.order_id
        LEFT JOIN dwh.dim_product p ON p.product_id = i.product_id""")
    bad = _one(conn, "SELECT (SELECT count(*) FROM validated.order_items) - (SELECT count(*) FROM wh_items),"
                     " (SELECT count(*) FROM wh_items WHERE product_key IS NULL),"
                     " (SELECT min(order_item_id) FROM wh_items WHERE product_key IS NULL)")
    if bad[0] or bad[1]:
        raise WarehouseError("DIMENSION_KEY_NOT_FOUND", f"items without order: {bad[0]}, without product: {bad[1]}"
                                                       f" (e.g. {bad[2]})")
    flags = [r[0] for r in conn.execute("""
        INSERT INTO dwh.fact_order_items AS f (order_item_id, order_id, customer_key, merchant_key, product_key,
            date_key, quantity, unit_price, line_discount, line_total, currency)
        SELECT order_item_id, order_id, customer_key, merchant_key, product_key, date_key, quantity, unit_price,
               line_discount, line_total, currency
        FROM wh_items
        ON CONFLICT (order_item_id) DO UPDATE SET
            order_id = EXCLUDED.order_id, customer_key = EXCLUDED.customer_key, merchant_key = EXCLUDED.merchant_key,
            product_key = EXCLUDED.product_key, date_key = EXCLUDED.date_key, quantity = EXCLUDED.quantity,
            unit_price = EXCLUDED.unit_price, line_discount = EXCLUDED.line_discount,
            line_total = EXCLUDED.line_total, currency = EXCLUDED.currency
        WHERE (f.order_id, f.customer_key, f.merchant_key, f.product_key, f.date_key, f.quantity, f.unit_price,
               f.line_discount, f.line_total, f.currency)
              IS DISTINCT FROM
              (EXCLUDED.order_id, EXCLUDED.customer_key, EXCLUDED.merchant_key, EXCLUDED.product_key,
               EXCLUDED.date_key, EXCLUDED.quantity, EXCLUDED.unit_price, EXCLUDED.line_discount,
               EXCLUDED.line_total, EXCLUDED.currency)
        RETURNING (xmax = 0)""")]
    stats.update(fact_order_items_inserted=sum(flags), fact_order_items_updated=len(flags) - sum(flags))
    return stats


def _reconcile(conn) -> dict:
    keys = _one(conn, """
        SELECT (SELECT count(*) FROM (SELECT order_id FROM validated.orders EXCEPT ALL
                                      SELECT order_id FROM dwh.fact_orders) a),
               (SELECT count(*) FROM (SELECT order_id FROM dwh.fact_orders EXCEPT ALL
                                      SELECT order_id FROM validated.orders) b),
               (SELECT count(*) FROM (SELECT order_item_id FROM validated.order_items EXCEPT ALL
                                      SELECT order_item_id FROM dwh.fact_order_items) c),
               (SELECT count(*) FROM (SELECT order_item_id FROM dwh.fact_order_items EXCEPT ALL
                                      SELECT order_item_id FROM validated.order_items) d)""")
    sums = conn.execute("""
        SELECT 'orders.total_amount' AS measure, currency, s.total AS source_sum, w.total AS dwh_sum
        FROM (SELECT currency, sum(total_amount) total FROM validated.orders GROUP BY currency) s
        FULL JOIN (SELECT currency, sum(total_amount) total FROM dwh.fact_orders GROUP BY currency) w USING (currency)
        UNION ALL
        SELECT 'order_items.line_total', currency, s.total, w.total
        FROM (SELECT currency, sum(line_total) total FROM validated.order_items GROUP BY currency) s
        FULL JOIN (SELECT currency, sum(line_total) total FROM dwh.fact_order_items GROUP BY currency) w USING (currency)
        ORDER BY 1, 2""").fetchall()
    result = {"orders_missing_in_dwh": keys[0], "orders_extra_in_dwh": keys[1],
              "items_missing_in_dwh": keys[2], "items_extra_in_dwh": keys[3],
              "sums": [{"measure": m, "currency": c, "source": str(s), "dwh": str(w)} for m, c, s, w in sums]}
    if any(keys) or any(s != w for _, _, s, w in sums):
        raise WarehouseError("RECONCILIATION_FAILED", str(result))
    return result


def run_warehouse(conn, student: str, changes_dir: Path | None = None) -> dict:
    """Everything in one transaction; WarehouseError or any DB error rolls it back."""
    with conn.transaction():
        report = {"publish_time": _one(conn, "SELECT now()")[0].isoformat()}
        report.update(_load_baseline_dimensions(conn, student))
        if changes_dir is not None:
            report.update(_apply_changes(conn, Path(changes_dir)))
        report.update(_load_facts(conn))
        report["reconciliation"] = _reconcile(conn)
    return report
