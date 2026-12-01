"""Lab 6 tests: SCD Type 1 / Type 2 planning and delta parsing. No database is needed."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from pipeline.warehouse import (CustomerChange, ProductChange, Version, WarehouseError, parse_customer_changes,
                                parse_product_changes, plan_type1, plan_type2, read_delta)

ROOT = Path(__file__).resolve().parents[2]
CHANGES = ROOT / "lab06" / "changes" / "S08"
T = datetime(2026, 9, 24, 10, tzinfo=timezone.utc)


def initial(city="Kyiv"):
    return {"S08-C1": [Version(1, city, "Ann", None)]}


def change(city, at=T, row=1, cid="S08-C1"):
    return CustomerChange(row, cid, "Ann", city, at)


# ---------- Type 2 ----------

def test_changed_city_closes_old_and_opens_new_version():
    plan = plan_type2(initial(), [change("Dnipro")])
    assert plan.actions == [("close", "S08-C1", T), ("insert", "S08-C1", "Ann", "Dnipro", T)]
    assert plan.count("NEW_VERSION") == 1


def test_unchanged_city_creates_no_version():
    plan = plan_type2(initial(), [change("Kyiv")])
    assert plan.actions == [] and plan.count("UNCHANGED") == 1


def test_repeat_of_applied_change_does_nothing():
    history = {"S08-C1": [Version(1, "Kyiv", "Ann", None, T), Version(2, "Dnipro", "Ann", T)]}
    plan = plan_type2(history, [change("Dnipro")])
    assert plan.actions == [] and plan.count("REPEAT") == 1


def test_conflict_under_same_version_is_an_error():
    history = {"S08-C1": [Version(1, "Kyiv", "Ann", None, T), Version(2, "Dnipro", "Ann", T)]}
    with pytest.raises(WarehouseError) as info:
        plan_type2(history, [change("Lviv")])
    assert info.value.code == "SCD2_CONFLICT"


def test_unknown_id_and_older_change_are_deferred():
    history = {"S08-C1": [Version(1, "Kyiv", "Ann", None, T), Version(2, "Dnipro", "Ann", T)]}
    plan = plan_type2(history, [change("Lviv", at=T - timedelta(days=1)), change("Odesa", cid="S08-C404", row=2)])
    assert plan.actions == []
    assert sorted(o for _, _, o in plan.outcomes) == ["OUT_OF_ORDER", "UNKNOWN_ID"]


def test_changes_are_applied_in_updated_at_order_not_file_order():
    later, earlier = change("Lviv", at=T + timedelta(hours=5), row=1), change("Dnipro", at=T, row=2)
    plan = plan_type2(initial(), [later, earlier])
    inserts = [a for a in plan.actions if a[0] == "insert"]
    assert [a[3] for a in inserts] == ["Dnipro", "Lviv"]


def test_unknown_city_is_kept_as_null():
    parsed = parse_customer_changes([{"customer_id": "S08-C1", "full_name": "Ann", "city": " ",
                                      "updated_at": "2026-09-24T10:00:00Z"}])
    assert parsed[0].city is None


def test_updated_at_without_offset_is_rejected():
    with pytest.raises(WarehouseError):
        parse_customer_changes([{"customer_id": "S08-C1", "full_name": "Ann", "city": "Kyiv",
                                 "updated_at": "2026-09-24 10:00:00"}])


# ---------- Type 1 ----------

def product(price="100.00", active=True, at=T, row=1, pid="S08-P1"):
    return ProductChange(row, pid, Decimal(price), active, at)


def test_newer_price_overwrites_and_sets_version():
    plan = plan_type1({"S08-P1": (Decimal("90.00"), True, None)}, [product()])
    assert plan.actions == [("update", "S08-P1", Decimal("100.00"), True, T)]


def test_repeat_of_same_version_is_no_op_and_older_version_is_stale():
    current = {"S08-P1": (Decimal("100.00"), True, T)}
    assert plan_type1(current, [product()]).actions == []
    stale = plan_type1(current, [product("80.00", at=T - timedelta(days=1))])
    assert stale.actions == [] and stale.count("STALE") == 1


def test_unmatched_product_is_listed_not_created():
    plan = plan_type1({"S08-P1": (Decimal("90.00"), True, None)}, [product(pid="S08-P999")])
    assert plan.actions == [] and plan.count("UNMATCHED") == 1


def test_same_version_with_other_values_is_conflict():
    with pytest.raises(WarehouseError) as info:
        plan_type1({"S08-P1": (Decimal("100.00"), True, T)}, [product("120.00")])
    assert info.value.code == "SCD1_CONFLICT"


# ---------- the real S08 delta files ----------

def test_s08_delta_files_parse():
    _, customers = read_delta(CHANGES / "customers_delta.csv")
    _, products = read_delta(CHANGES / "products_delta.csv")
    assert len(parse_customer_changes(customers)) == 18
    parsed = parse_product_changes(products)
    assert len(parsed) == 30
    assert all(p.updated_at.tzinfo is not None for p in parsed)
