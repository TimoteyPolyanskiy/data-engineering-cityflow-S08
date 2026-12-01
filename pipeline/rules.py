"""Quality rules Q01-Q10 for CityFlow (lab 5). Pure functions: no database access.

Flow: check_export (Q01) -> row checks (Q02-Q04, Q08) -> key groups (Q05 duplicate, Q06 conflict)
-> references to accepted parents (Q07) -> warnings (Q09, Q10) -> run status.
Every input row gets exactly one decision: accepted, rejected or duplicate.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

CONTRACT_PATH = Path(__file__).resolve().parents[1] / "contracts" / "cityflow_v1.json"
EXPORT_FILES = {
    "core_customers.json", "core_merchants.json", "core_products.json", "core_orders.json",
    "core_order_items.json", "api_orders.json", "events.json",
}
CENT = Decimal("0.01")
MONEY_LIMIT = Decimal("1e10")  # numeric(12,2) in validated tables
ENTITY_ORDER = ("orders", "items", "events")

# reason code -> rule id (stable list, also documented in the contract)
REASON_RULE = {
    "MISSING_ID": "Q02", "ID_NOT_STRING": "Q02",
    "INVALID_TIMESTAMP": "Q03", "INVALID_MONEY": "Q03", "INVALID_QUANTITY": "Q03",
    "INVALID_CURRENCY": "Q04", "NEGATIVE_AMOUNT": "Q04", "INVALID_STATUS": "Q04",
    "DUPLICATE_OF_ACCEPTED": "Q05",
    "KEY_CONFLICT": "Q06",
    "CUSTOMER_NOT_FOUND": "Q07", "MERCHANT_NOT_FOUND": "Q07", "ORDER_NOT_FOUND": "Q07",
    "PRODUCT_NOT_FOUND": "Q07", "PARENT_REJECTED": "Q07",
    "PAYLOAD_VERSION_NOT_SUPPORTED": "Q08", "EVENT_TYPE_NOT_ALLOWED": "Q08",
    "MISSING_REQUIRED_FIELD": "Q08",
}
SEVERITY = {"Q01": "BLOCK", "Q02": "REJECT", "Q03": "REJECT", "Q04": "REJECT", "Q05": "DUPLICATE",
            "Q06": "REJECT", "Q07": "REJECT", "Q08": "REJECT", "Q09": "WARN", "Q10": "WARN"}
# identifier fields checked by Q02 (first one is the business key)
ID_FIELDS = {
    "orders": ("order_id", "customer_id", "merchant_id"),
    "items": ("order_item_id", "order_id", "product_id"),
    "events": ("event_id", "order_id"),
}


class BlockedError(Exception):
    """A BLOCK rule fired: the whole run stops without publishing."""

    def __init__(self, code: str, details: dict):
        super().__init__(code)
        self.code = code
        self.details = details


@dataclass
class Row:
    entity: str
    source_name: str
    source_row_no: int  # position in the JSON array, from 1
    payload: object
    key: str | None = None
    reasons: list[str] = field(default_factory=list)
    decision: str = ""

    @property
    def order(self) -> tuple[str, int]:
        return (self.source_name, self.source_row_no)


@dataclass
class Result:
    rows: list[Row]
    rule_results: list[dict]
    status: str  # PASS / WARN / BLOCKED
    error_code: str | None
    counts: dict
    accepted_sums: dict  # currency -> Decimal sum of total_amount of accepted orders


def load_contract(path: Path = CONTRACT_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_time(value: object) -> datetime | None:
    """ISO 8601 string with an explicit offset or Z -> aware datetime in UTC; anything else -> None."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def parse_money(value: object) -> Decimal | None:
    """Decimal string (or int) with at most 2 decimal places; JSON floats are not money."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    try:
        amount = Decimal(str(value).strip()) if str(value).strip() else None
    except InvalidOperation:
        return None
    if amount is None or not amount.is_finite() or abs(amount) >= MONEY_LIMIT:
        return None
    if amount != amount.quantize(CENT):
        return None
    return amount.quantize(CENT)


def _is_empty(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


# ---------- Q01: export completeness ----------

def check_export(directory: Path, student_id: str) -> tuple[dict, dict]:
    """Returns (data by file stem, manifest). Raises BlockedError if the export is not complete."""
    directory = Path(directory)
    problems: list[str] = []
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        raise BlockedError("Q01_EXPORT_INCOMPLETE", {"problems": ["EXPORT_FILE_MISSING:manifest.json"]})
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("student_id") != student_id:
        problems.append(f"STUDENT_MISMATCH:{manifest.get('student_id')}")
    listed = set(manifest.get("files", {}))
    for name in sorted(EXPORT_FILES - listed):
        problems.append(f"EXPORT_FILE_MISSING:{name}")
    for name in sorted(listed - EXPORT_FILES):
        problems.append(f"EXPORT_UNEXPECTED_FILE:{name}")
    data: dict[str, list] = {}
    for name in sorted(listed & EXPORT_FILES):
        meta = manifest["files"][name]
        path = directory / name
        if not path.is_file():
            problems.append(f"EXPORT_FILE_MISSING:{name}")
            continue
        body = path.read_bytes()
        if hashlib.sha256(body).hexdigest() != meta.get("sha256"):
            problems.append(f"EXPORT_CHECKSUM_MISMATCH:{name}")
            continue
        records = json.loads(body)
        if not isinstance(records, list) or len(records) != meta.get("rows"):
            problems.append(f"EXPORT_COUNT_MISMATCH:{name}")
            continue
        data[name.removesuffix(".json")] = records
    if problems:
        raise BlockedError("Q01_EXPORT_INCOMPLETE", {"problems": problems})
    return data, manifest


# ---------- Q02-Q04, Q08: checks of one row ----------

def row_reasons(entity: str, payload: object, contract: dict) -> list[str]:
    if not isinstance(payload, dict):
        return ["MISSING_ID"]
    spec = contract["entities"][entity]
    allowed = contract["allowed"]
    reasons: list[str] = []
    for name in ID_FIELDS[entity]:
        value = payload.get(name)
        if _is_empty(value):
            reasons.append("MISSING_ID")
        elif not isinstance(value, str):
            reasons.append("ID_NOT_STRING")
    if entity == "events":
        for name in spec["required"]:
            if name not in ID_FIELDS[entity] and _is_empty(payload.get(name)):
                reasons.append("MISSING_REQUIRED_FIELD")
        version = payload.get("payload_version")
        if isinstance(version, bool) or version not in allowed["payload_version"]:
            reasons.append("PAYLOAD_VERSION_NOT_SUPPORTED")
        if payload.get("event_type") not in allowed["event_type"]:
            reasons.append("EVENT_TYPE_NOT_ALLOWED")
    for name in spec["timestamps"]:
        value = payload.get(name)
        if entity == "events" and _is_empty(value):
            continue  # already MISSING_REQUIRED_FIELD
        if parse_time(value) is None:
            reasons.append("INVALID_TIMESTAMP")
    for name in spec["money"]:
        amount = parse_money(payload.get(name))
        if amount is None:
            reasons.append("INVALID_MONEY")
        elif amount < 0:
            reasons.append("NEGATIVE_AMOUNT")
    if entity == "items":
        quantity = payload.get("quantity")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            reasons.append("INVALID_QUANTITY")
    if entity in ("orders", "items") and payload.get("currency") not in allowed["currency"]:
        reasons.append("INVALID_CURRENCY")
    if entity == "orders" and payload.get("order_status") not in allowed["order_status"]:
        reasons.append("INVALID_STATUS")
    return list(dict.fromkeys(reasons))  # unique, stable order


def business_view(entity: str, payload: dict, contract: dict) -> str:
    """Normalized business fields as a canonical JSON string (technical fields excluded)."""
    spec = contract["entities"][entity]
    if "business_fields" in spec:
        names = spec["business_fields"]
    else:
        names = sorted(k for k in payload if k not in spec["technical_fields"])
    view = {}
    for name in names:
        value = payload.get(name, "<missing>")
        if name in spec["timestamps"] and parse_time(value) is not None:
            value = parse_time(value).isoformat()
        elif name in spec["money"] and parse_money(value) is not None:
            value = str(parse_money(value))
        view[name] = value
    return json.dumps(view, sort_keys=True, ensure_ascii=False, default=str)


# ---------- Q05/Q06: key groups ----------

def _classify_groups(rows: list[Row], contract: dict) -> list[tuple[Row, list[Row]]]:
    """Marks conflicts and duplicates. Returns (kept copy, other copies) for every non-conflicting key."""
    groups: dict[str, list[Row]] = {}
    for row in rows:
        if row.key is not None:
            groups.setdefault(row.key, []).append(row)
    kept = []
    for key in sorted(groups):
        group = sorted(groups[key], key=lambda r: r.order)
        versions = {business_view(r.entity, r.payload, contract) for r in group}
        if len(versions) > 1:
            for row in group:
                row.reasons.append("KEY_CONFLICT")
            continue
        kept.append((group[0], group[1:]))
    return kept


def _set_decisions(kept: list[tuple[Row, list[Row]]], rows: list[Row]) -> None:
    for row in rows:
        if row.reasons:
            row.decision = "rejected"
    for first, copies in kept:
        first.decision = "rejected" if first.reasons else "accepted"
        for copy in copies:
            if first.decision == "accepted":
                copy.decision, copy.reasons = "duplicate", ["DUPLICATE_OF_ACCEPTED"]
            else:  # a copy of a rejected record is rejected for the same reasons
                copy.decision, copy.reasons = "rejected", list(first.reasons)


def _make_rows(entity: str, sources: dict[str, list], contract: dict) -> list[Row]:
    key_name = contract["entities"][entity]["key"]
    rows = []
    for source_name in sorted(sources):
        for number, payload in enumerate(sources[source_name], start=1):
            row = Row(entity, source_name, number, payload)
            row.reasons = row_reasons(entity, payload, contract)
            value = payload.get(key_name) if isinstance(payload, dict) else None
            if isinstance(value, str) and value.strip():
                row.key = value
            rows.append(row)
    return rows


def _check_parent(row: Row, field_name: str, accepted: set, known: set) -> None:
    value = row.payload.get(field_name) if isinstance(row.payload, dict) else None
    if not isinstance(value, str) or not value.strip():
        return  # already MISSING_ID / ID_NOT_STRING
    if value in accepted:
        return
    row.reasons.append("PARENT_REJECTED" if value in known else "ORDER_NOT_FOUND")


def evaluate(entities: dict[str, dict[str, list]], contract: dict, reference_time: datetime,
             lookups: dict[str, set] | None = None, fixed_orders: set | None = None) -> Result:
    """entities: {"orders": {source_name: [payload, ...]}, "items": {...}, "events": {...}}.
    lookups: core keys {"customers", "merchants", "products"}; None skips those references (fixture).
    fixed_orders: parent order ids given by a fixture instead of validated orders.
    """
    rows_by_entity = {e: _make_rows(e, entities.get(e, {}), contract) for e in ENTITY_ORDER}

    # orders: groups first, then references to core reference tables
    order_rows = rows_by_entity["orders"]
    kept_orders = _classify_groups(order_rows, contract)
    if lookups is not None:
        for first, _ in kept_orders:
            p = first.payload
            if isinstance(p.get("customer_id"), str) and p["customer_id"] not in lookups["customers"]:
                first.reasons.append("CUSTOMER_NOT_FOUND")
            if isinstance(p.get("merchant_id"), str) and p["merchant_id"] not in lookups["merchants"]:
                first.reasons.append("MERCHANT_NOT_FOUND")
    _set_decisions(kept_orders, order_rows)
    if fixed_orders is not None:
        accepted_orders, known_orders = set(fixed_orders), set(fixed_orders)
    else:
        accepted_orders = {r.key for r in order_rows if r.decision == "accepted"}
        known_orders = {r.key for r in order_rows if r.key is not None}

    # items and events: groups, then references to accepted parents only
    for entity in ("items", "events"):
        rows = rows_by_entity[entity]
        kept = _classify_groups(rows, contract)
        for first, _ in kept:
            _check_parent(first, "order_id", accepted_orders, known_orders)
            if entity == "items" and lookups is not None:
                product = first.payload.get("product_id")
                if isinstance(product, str) and product not in lookups["products"]:
                    first.reasons.append("PRODUCT_NOT_FOUND")
        in_groups = {id(r) for first, copies in kept for r in (first, *copies)}
        for row in rows:  # conflicting rows: report a missing parent too
            if id(row) not in in_groups:
                _check_parent(row, "order_id", accepted_orders, known_orders)
        _set_decisions(kept, rows)

    all_rows = [r for e in ENTITY_ORDER for r in rows_by_entity[e]]
    for row in all_rows:
        row.reasons = list(dict.fromkeys(row.reasons))
        assert row.decision in ("accepted", "rejected", "duplicate"), row

    counts = {}
    for entity in ENTITY_ORDER:
        rows = rows_by_entity[entity]
        c = {d: sum(r.decision == d for r in rows) for d in ("accepted", "rejected", "duplicate")}
        c["input"] = len(rows)
        counts[entity] = c

    # rule results: how many rows violate each rule (one row may violate several rules)
    rule_rows: dict[str, set] = {rid: set() for rid in SEVERITY}
    reason_counts: dict[str, dict[str, int]] = {rid: {} for rid in SEVERITY}
    for row in all_rows:
        for reason in row.reasons:
            rid = REASON_RULE[reason]
            rule_rows[rid].add(id(row))
            reason_counts[rid][reason] = reason_counts[rid].get(reason, 0) + 1

    tolerance = Decimal(contract["thresholds"]["amount_tolerance"])
    accepted_order_rows = [r for r in order_rows if r.decision == "accepted"]
    mismatched = []
    sums: dict[str, Decimal] = {}
    for row in accepted_order_rows:
        p = row.payload
        total = parse_money(p["total_amount"])
        expected = parse_money(p["subtotal_amount"]) + parse_money(p["delivery_fee"]) - parse_money(p["discount_amount"])
        if abs(total - expected) > tolerance:
            mismatched.append({"order_id": row.key, "total_amount": str(total), "computed": str(expected)})
        sums[p["currency"]] = sums.get(p["currency"], Decimal("0")) + total

    freshness = timedelta(days=contract["thresholds"]["freshness_days"])
    accepted_events = [r for r in rows_by_entity["events"] if r.decision == "accepted"]
    latest = max((parse_time(r.payload["available_at"]) for r in accepted_events), default=None)
    stale = latest is not None and reference_time - latest > freshness

    rule_results = []
    for rid, severity in SEVERITY.items():
        if rid == "Q01":
            failed, details = 0, {"problems": []}
        elif rid == "Q09":
            failed, details = len(mismatched), {"orders": mismatched}
        elif rid == "Q10":
            failed = int(stale)
            details = {"reference_time": reference_time.isoformat(),
                       "max_available_at": latest.isoformat() if latest else None,
                       "lag_hours": round((reference_time - latest).total_seconds() / 3600, 2) if latest else None,
                       "threshold_days": contract["thresholds"]["freshness_days"]}
        else:
            failed, details = len(rule_rows[rid]), {"reason_counts": reason_counts[rid]}
        rule_results.append({"rule_id": rid, "severity": severity, "failed_count": failed, "details": details})

    error_code = None
    empty = [e for e in ENTITY_ORDER if counts[e]["input"] > 0 and counts[e]["accepted"] == 0]
    if empty:
        status, error_code = "BLOCKED", "NO_ACCEPTED_KEYS:" + ",".join(empty)
    elif mismatched or stale:
        status = "WARN"
    else:
        status = "PASS"
    return Result(all_rows, rule_results, status, error_code, counts, sums)


def evaluate_export(data: dict[str, list], contract: dict, reference_time: datetime) -> Result:
    entities = {
        e: {s: data[s] for s in contract["entities"][e]["sources"]} for e in ENTITY_ORDER
    }
    lookups = {
        "customers": {r["customer_id"] for r in data["core_customers"]},
        "merchants": {r["merchant_id"] for r in data["core_merchants"]},
        "products": {r["product_id"] for r in data["core_products"]},
    }
    return evaluate(entities, contract, reference_time, lookups=lookups)


def evaluate_fixture(fixture: dict, contract: dict) -> Result:
    """Test scope: only events are classified; the 8 embedded orders are their parents."""
    events = fixture["events"]
    expected = fixture["expected_event_rows"]
    if len(events) != expected:
        raise BlockedError("Q01_EXPORT_INCOMPLETE",
                           {"problems": [f"EXPORT_COUNT_MISMATCH:events:{len(events)}!={expected}"]})
    reference_time = parse_time(fixture["reference_time"])
    orders = {o["order_id"] for o in fixture["orders"]}
    return evaluate({"events": {"events": events}}, contract, reference_time, fixed_orders=orders)
