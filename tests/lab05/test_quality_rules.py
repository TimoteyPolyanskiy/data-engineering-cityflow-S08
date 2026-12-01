"""Lab 5 tests: rules on S08 fixtures and small hand-made inputs. No database is needed."""

import copy
import json
import random
from datetime import datetime, timezone
from pathlib import Path

import pytest

from pipeline import rules

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "lab05" / "test_data" / "S08"
CONTRACT = rules.load_contract()
REF = datetime(2026, 9, 8, 8, tzinfo=timezone.utc)


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def event_counts(result: rules.Result) -> dict:
    return result.counts["events"]


def accepted_ids(result: rules.Result) -> set:
    return {r.key for r in result.rows if r.entity == "events" and r.decision == "accepted"}


# ---------- fixtures from lab05/test_data/S08 ----------

def test_normal_fixture_accepts_all_24_events():
    result = rules.evaluate_fixture(load("normal"), CONTRACT)
    assert event_counts(result) == {"input": 24, "accepted": 24, "rejected": 0, "duplicate": 0}
    assert result.status == "PASS"


def test_mixed_fixture_counts():
    result = rules.evaluate_fixture(load("mixed"), CONTRACT)
    c = event_counts(result)
    assert c == {"input": 30, "accepted": 23, "rejected": 6, "duplicate": 1}
    assert c["input"] == c["accepted"] + c["rejected"] + c["duplicate"]


def test_mixed_fixture_reasons_point_to_the_planted_problems():
    result = rules.evaluate_fixture(load("mixed"), CONTRACT)
    reasons = sorted(code for r in result.rows if r.decision == "rejected" for code in r.reasons)
    assert reasons == sorted(["MISSING_ID", "EVENT_TYPE_NOT_ALLOWED", "ORDER_NOT_FOUND", "INVALID_TIMESTAMP",
                              "KEY_CONFLICT", "KEY_CONFLICT"])
    conflict_keys = {r.key for r in result.rows if "KEY_CONFLICT" in r.reasons}
    assert len(conflict_keys) == 1  # both copies of one event_id are rejected, not the "latest" one


def test_mixed_fixture_order_does_not_change_the_result():
    original = rules.evaluate_fixture(load("mixed"), CONTRACT)
    for seed in range(5):
        shuffled = load("mixed")
        random.Random(seed).shuffle(shuffled["events"])
        result = rules.evaluate_fixture(shuffled, CONTRACT)
        assert event_counts(result) == event_counts(original)
        assert accepted_ids(result) == accepted_ids(original)


def test_reversed_mixed_fixture_keeps_counts():
    reversed_fixture = load("mixed")
    reversed_fixture["events"].reverse()
    result = rules.evaluate_fixture(reversed_fixture, CONTRACT)
    assert event_counts(result) == {"input": 30, "accepted": 23, "rejected": 6, "duplicate": 1}


def test_incomplete_fixture_is_blocked():
    with pytest.raises(rules.BlockedError) as info:
        rules.evaluate_fixture(load("incomplete"), CONTRACT)
    assert info.value.code == "Q01_EXPORT_INCOMPLETE"


# ---------- single rules on hand-made rows ----------

ORDER = {"order_id": "S08-O1", "customer_id": "S08-C1", "merchant_id": "S08-M1",
         "created_at": "2026-09-01T10:00:00Z", "order_status": "delivered", "currency": "UAH",
         "subtotal_amount": "100.00", "delivery_fee": "20.00", "discount_amount": "0.00", "total_amount": "120.00"}
ITEM = {"order_item_id": "S08-I1", "order_id": "S08-O1", "product_id": "S08-P1", "quantity": 2,
        "unit_price": "50.00", "line_discount": "0.00", "line_total": "100.00", "currency": "UAH"}
EVENT = {"event_id": "S08-E1", "delivery_id": "S08-D1", "order_id": "S08-O1", "event_type": "delivered",
         "occurred_at": "2026-09-01T11:00:00Z", "available_at": "2026-09-01T11:05:00Z",
         "payload_version": 1, "source_batch_id": "b1"}
LOOKUPS = {"customers": {"S08-C1"}, "merchants": {"S08-M1"}, "products": {"S08-P1"}}


def run(orders=(), items=(), events=(), api_orders=(), ref=REF):
    entities = {"orders": {"core_orders": list(orders), "api_orders": list(api_orders)},
                "items": {"core_order_items": list(items)}, "events": {"events": list(events)}}
    return rules.evaluate(copy.deepcopy(entities), CONTRACT, ref, lookups=LOOKUPS)


def decision(result, entity, source_row_no=1, source_name=None):
    for r in result.rows:
        if r.entity == entity and r.source_row_no == source_row_no and (source_name in (None, r.source_name)):
            return r.decision, r.reasons
    raise LookupError


def test_clean_rows_are_accepted_and_balanced():
    result = run([ORDER], [ITEM], [EVENT])
    assert result.status == "PASS"
    for entity in ("orders", "items", "events"):
        c = result.counts[entity]
        assert c == {"input": 1, "accepted": 1, "rejected": 0, "duplicate": 0}


def test_numeric_id_and_float_money_are_rejected():
    bad = {**ORDER, "order_id": 6001, "total_amount": 120.0}
    d, reasons = decision(run([bad, ORDER]), "orders")
    assert d == "rejected"
    assert "ID_NOT_STRING" in reasons and "INVALID_MONEY" in reasons


def test_timestamp_without_offset_is_rejected():
    d, reasons = decision(run([{**ORDER, "created_at": "2026-09-01 10:00:00"}]), "orders")
    assert (d, reasons) == ("rejected", ["INVALID_TIMESTAMP"])


def test_quantity_must_be_positive_integer():
    for quantity in (0, -1, 1.5, "2", True):
        d, reasons = decision(run([ORDER], [{**ITEM, "quantity": quantity}]), "items")
        assert (d, reasons) == ("rejected", ["INVALID_QUANTITY"]), quantity


def test_currency_with_space_is_rejected_not_normalized():
    d, reasons = decision(run([{**ORDER, "currency": "UA H"}, {**ORDER, "order_id": "S08-O2"}]), "orders")
    assert (d, reasons) == ("rejected", ["INVALID_CURRENCY"])


def test_negative_amount_and_unknown_status():
    d, reasons = decision(run([{**ORDER, "delivery_fee": "-1.00", "order_status": "lost"}]), "orders")
    assert d == "rejected" and set(reasons) == {"NEGATIVE_AMOUNT", "INVALID_STATUS"}


def test_same_order_in_core_and_api_is_one_accepted_plus_duplicate():
    api_copy = {**ORDER, "delivery_fee": "20.0", "source_batch_id": "batch_01", "source_available_at": "x",
                "_source_key": "S08-O1"}  # technical fields and "20.0" vs "20.00" do not matter
    result = run([ORDER], api_orders=[api_copy])
    assert result.counts["orders"] == {"input": 2, "accepted": 1, "rejected": 0, "duplicate": 1}


def test_conflicting_versions_reject_the_whole_group():
    changed = {**ORDER, "total_amount": "125.00"}
    result = run([ORDER], [ITEM], [EVENT], api_orders=[changed])
    assert result.counts["orders"] == {"input": 2, "accepted": 0, "rejected": 2, "duplicate": 0}
    assert all("KEY_CONFLICT" in r.reasons for r in result.rows if r.entity == "orders")
    # children of the rejected order are rejected explicitly, not lost
    assert decision(result, "items") == ("rejected", ["PARENT_REJECTED"])
    assert decision(result, "events") == ("rejected", ["PARENT_REJECTED"])
    assert result.status == "BLOCKED"  # orders had input but no accepted key


def test_child_of_missing_order_and_missing_product():
    orphan_item = {**ITEM, "order_item_id": "S08-I2", "order_id": "S08-O404", "product_id": "S08-P404"}
    result = run([ORDER], [ITEM, orphan_item], [EVENT])
    d, reasons = decision(result, "items", 2)
    assert d == "rejected" and set(reasons) == {"ORDER_NOT_FOUND", "PRODUCT_NOT_FOUND"}


def test_unknown_customer_rejects_order():
    d, reasons = decision(run([{**ORDER, "customer_id": "S08-C404"}, {**ORDER, "order_id": "S08-O2"}]), "orders")
    assert (d, reasons) == ("rejected", ["CUSTOMER_NOT_FOUND"])


def test_event_version_type_and_required_fields():
    bad = {**EVENT, "event_id": "S08-E2", "payload_version": 2, "event_type": "cancelled", "delivery_id": None}
    d, reasons = decision(run([ORDER], [ITEM], [EVENT, bad]), "events", 2)
    assert d == "rejected"
    assert set(reasons) == {"PAYLOAD_VERSION_NOT_SUPPORTED", "EVENT_TYPE_NOT_ALLOWED", "MISSING_REQUIRED_FIELD"}


def test_several_violations_count_as_one_rejected_row():
    bad = {**EVENT, "event_id": "S08-E2", "payload_version": 2, "event_type": "cancelled", "order_id": "S08-O404"}
    result = run([ORDER], [ITEM], [EVENT, bad])
    assert result.counts["events"]["rejected"] == 1
    failed = {r["rule_id"]: r["failed_count"] for r in result.rule_results}
    assert failed["Q07"] == 1 and failed["Q08"] == 1  # two rules violated by one row


def test_q09_total_mismatch_is_only_a_warning():
    odd = {**ORDER, "total_amount": "121.00"}
    result = run([odd], [ITEM], [EVENT])
    assert result.status == "WARN"
    assert result.counts["orders"]["accepted"] == 1
    q09 = next(r for r in result.rule_results if r["rule_id"] == "Q09")
    assert q09["failed_count"] == 1 and q09["details"]["orders"][0]["total_amount"] == "121.00"


def test_q10_freshness_uses_reference_time_not_the_clock():
    fresh = run([ORDER], [ITEM], [EVENT], ref=REF)
    late = run([ORDER], [ITEM], [EVENT], ref=datetime(2026, 10, 15, 8, tzinfo=timezone.utc))
    assert fresh.status == "PASS"
    assert late.status == "WARN"
    assert next(r for r in late.rule_results if r["rule_id"] == "Q10")["failed_count"] == 1


def test_sums_are_kept_per_currency():
    usd = {**ORDER, "order_id": "S08-O2", "currency": "USD", "total_amount": "120.00"}
    result = run([ORDER, usd], [ITEM], [EVENT])
    assert {k: str(v) for k, v in result.accepted_sums.items()} == {"UAH": "120.00", "USD": "120.00"}


# ---------- Q01 on an export directory ----------

def make_export(tmp_path: Path, drop: str | None = None, tamper: str | None = None) -> Path:
    import hashlib
    files = {"core_customers": [{"customer_id": "S08-C1"}], "core_merchants": [{"merchant_id": "S08-M1"}],
             "core_products": [{"product_id": "S08-P1"}], "core_orders": [ORDER], "core_order_items": [ITEM],
             "api_orders": [], "events": [EVENT]}
    manifest = {"student_id": "S08", "files": {}}
    for name, records in files.items():
        body = (json.dumps(records) + "\n").encode()
        manifest["files"][name + ".json"] = {"rows": len(records), "sha256": hashlib.sha256(body).hexdigest()}
        if name != drop:
            (tmp_path / f"{name}.json").write_bytes(body + (b" " if name == tamper else b""))
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    return tmp_path


def test_complete_export_passes_q01(tmp_path):
    data, manifest = rules.check_export(make_export(tmp_path), "S08")
    assert len(data) == 7 and manifest["student_id"] == "S08"


@pytest.mark.parametrize("kwargs, problem", [
    ({"drop": "events"}, "EXPORT_FILE_MISSING:events.json"),
    ({"tamper": "core_orders"}, "EXPORT_CHECKSUM_MISMATCH:core_orders.json"),
])
def test_incomplete_or_changed_export_is_blocked(tmp_path, kwargs, problem):
    with pytest.raises(rules.BlockedError) as info:
        rules.check_export(make_export(tmp_path, **kwargs), "S08")
    assert problem in info.value.details["problems"]


def test_export_of_another_student_is_blocked(tmp_path):
    with pytest.raises(rules.BlockedError) as info:
        rules.check_export(make_export(tmp_path), "S03")
    assert info.value.details["problems"] == ["STUDENT_MISMATCH:S08"]
