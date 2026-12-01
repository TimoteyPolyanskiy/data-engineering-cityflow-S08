"""CLI: python -m pipeline quality --student S08 --input runtime/source_01 --reference-time 2026-09-08T08:00:00Z
     python -m pipeline warehouse --student S08 [--changes lab06/changes/S08]

--input is an export directory (scope project: results are published to validated)
or a fixture JSON file from lab05/test_data (scope test: nothing is published).
--dry-run checks an export without publishing (scope dry_run).
Exit codes (quality): 0 PASS/WARN, 2 BLOCKED, 1 FAILED. Exit codes (warehouse): 0 loaded, 1 FAILED (rolled back).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path

from . import rules

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "runtime" / "quality_reports"
EXIT = {"PASS": 0, "WARN": 0, "BLOCKED": 2, "FAILED": 1}


def _manifest_for(path: Path) -> dict:
    """What goes into quality.runs.source_manifest (no secrets, no payloads)."""
    if path.is_file():
        body = path.read_bytes()
        fixture = json.loads(body)
        return {"fixture": path.name, "fixture_id": fixture.get("fixture_id"),
                "sha256": hashlib.sha256(body).hexdigest(), "events": len(fixture.get("events", [])),
                "expected_event_rows": fixture.get("expected_event_rows")}
    manifest_path = path / "manifest.json"
    if manifest_path.is_file():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    return {"directory": path.name, "manifest": None}


def _print_counts(counts: dict) -> None:
    print(f"{'entity':<8} {'input':>6} {'accepted':>8} {'rejected':>8} {'duplicate':>9}  balance")
    for entity, c in counts.items():
        if c["input"] == 0:
            continue
        ok = c["input"] == c["accepted"] + c["rejected"] + c["duplicate"]
        print(f"{entity:<8} {c['input']:>6} {c['accepted']:>8} {c['rejected']:>8} {c['duplicate']:>9}  {'OK' if ok else 'MISMATCH'}")


def quality(args: argparse.Namespace) -> int:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("Set DATABASE_URL in the terminal first (it is not read from .env).", file=sys.stderr)
        return EXIT["FAILED"]
    reference_time = rules.parse_time(args.reference_time)
    if reference_time is None:
        print("--reference-time must be ISO 8601 with Z or an offset.", file=sys.stderr)
        return EXIT["FAILED"]
    contract = rules.load_contract(args.contract)
    source = Path(args.input)
    if source.is_file():
        scope = "test"
    else:
        scope = "dry_run" if args.dry_run else "project"
    run_id = uuid.uuid4()
    report = {"run_id": str(run_id), "student_id": args.student, "scope": scope, "input": str(source),
              "reference_time": reference_time.isoformat(), "contract_version": contract["contract_version"]}

    import psycopg  # imported here so that the pure rules and tests do not need a database driver

    from . import store

    try:
        conn = psycopg.connect(dsn, autocommit=True)
    except psycopg.Error as exc:  # do not echo the message: it may contain the host
        print(f"FAILED: cannot connect to PostgreSQL ({type(exc).__name__})", file=sys.stderr)
        return EXIT["FAILED"]
    with conn:
        store.register_running(conn, run_id, args.student, scope, reference_time,
                               contract["contract_version"], _manifest_for(source))
        try:
            if scope == "test":
                fixture = json.loads(source.read_text(encoding="utf-8"))
                if fixture.get("student_id") != args.student:
                    raise rules.BlockedError("Q01_EXPORT_INCOMPLETE",
                                             {"problems": [f"STUDENT_MISMATCH:{fixture.get('student_id')}"]})
                result = rules.evaluate_fixture(fixture, contract)
            else:
                data, _ = rules.check_export(source, args.student)
                result = rules.evaluate_export(data, contract, reference_time)
        except rules.BlockedError as blocked:
            q01 = {"rule_id": "Q01", "severity": "BLOCK", "failed_count": len(blocked.details["problems"]),
                   "details": blocked.details}
            store.finish_blocked(conn, run_id, blocked.code, [q01])
            report.update(status="BLOCKED", error_code=blocked.code, rule_results=[q01], published=False)
            return _finish(report)
        except Exception as exc:  # a program error is FAILED, never "zero problems"
            store.mark_failed(conn, run_id, type(exc).__name__)
            report.update(status="FAILED", error_code=type(exc).__name__, published=False)
            return _finish(report)

        report.update(counts=result.counts, rule_results=result.rule_results,
                      accepted_sums={k: str(v) for k, v in sorted(result.accepted_sums.items())})
        if result.status == "BLOCKED":
            store.finish_blocked(conn, run_id, result.error_code, result.rule_results)
            report.update(status="BLOCKED", error_code=result.error_code, published=False)
            return _finish(report)
        try:
            sums = store.save_and_publish(conn, run_id, result, publish=(scope == "project"),
                                          fail_before_commit=args.fail_before_commit)
        except Exception as exc:  # rollback already happened in the transaction block
            code = str(exc) if isinstance(exc, store.InjectedFailure) else type(exc).__name__
            store.mark_failed(conn, run_id, code)
            report.update(status="FAILED", error_code=code, published=False)
            return _finish(report)
        report.update(status=result.status, published=(scope == "project"),
                      validated_sums={k: str(v) for k, v in sorted(sums.items())})
        return _finish(report)


def _finish(report: dict) -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"{report['run_id']}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"run_id: {report['run_id']}")
    print(f"scope: {report['scope']}  status: {report['status']}" +
          (f"  error_code: {report['error_code']}" if report.get("error_code") else ""))
    if "counts" in report:
        _print_counts(report["counts"])
    for r in report.get("rule_results", []):
        if r["failed_count"]:
            print(f"  {r['rule_id']} {r['severity']:<9} failed={r['failed_count']}")
            for problem in r["details"].get("problems", []) if r["rule_id"] == "Q01" else []:
                print(f"      {problem}")
            if r["rule_id"] == "Q10":
                print(f"      max(available_at) {r['details']['max_available_at']}, lag {r['details']['lag_hours']} h"
                      f" > {r['details']['threshold_days']} days")
    if report.get("accepted_sums"):
        print("accepted orders total_amount by currency: " +
              ", ".join(f"{k} {v}" for k, v in report["accepted_sums"].items()))
    if report.get("validated_sums"):
        print("validated.orders total_amount by currency: " +
              ", ".join(f"{k} {v}" for k, v in report["validated_sums"].items()))
    print(f"published to validated: {'yes' if report.get('published') else 'no'}")
    print(f"report: {path.relative_to(ROOT)}")
    return EXIT[report["status"]]


def warehouse(args: argparse.Namespace) -> int:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("Set DATABASE_URL in the terminal first (it is not read from .env).", file=sys.stderr)
        return 1
    import psycopg

    from .warehouse import WarehouseError, run_warehouse

    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            report = run_warehouse(conn, args.student, Path(args.changes) if args.changes else None)
    except WarehouseError as exc:
        print(f"FAILED (rolled back): {exc}")
        return 1
    except psycopg.Error as exc:  # do not echo the message: it may contain the host
        print(f"FAILED (rolled back): database error {type(exc).__name__}")
        return 1
    report_dir = ROOT / "runtime" / "warehouse_reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = report["publish_time"].replace(":", "").replace("+", "_")
    path = report_dir / f"warehouse_{stamp}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"warehouse load OK (one transaction), publish_time {report['publish_time']}")
    print("dimensions inserted: merchant {dim_merchant_inserted}, product {dim_product_inserted},"
          " customer initial versions {dim_customer_initial_inserted}".format(**report))
    if "customers_delta" in report:
        c, p = report["customers_delta"], report["products_delta"]
        print(f"customers_delta: rows {c['rows']}, new versions {c['new_version']}, unchanged {c['unchanged']},"
              f" repeat {c['repeat']}, unknown {c['unknown_id']}, out of order {c['out_of_order']}")
        print(f"products_delta: rows {p['rows']}, updated {p['updated']}, repeat {p['repeat']},"
              f" unmatched {p['unmatched']}, stale {p['stale']}")
    print("fact_orders: inserted {fact_orders_inserted}, updated {fact_orders_updated};"
          " fact_order_items: inserted {fact_order_items_inserted}, updated {fact_order_items_updated}".format(**report))
    r = report["reconciliation"]
    print(f"keys EXCEPT ALL: orders {r['orders_missing_in_dwh']}/{r['orders_extra_in_dwh']},"
          f" items {r['items_missing_in_dwh']}/{r['items_extra_in_dwh']}")
    for row in r["sums"]:
        print(f"  {row['measure']:<24} {row['currency']}  source {row['source']:>12}  dwh {row['dwh']:>12}")
    print(f"report: {path.relative_to(ROOT)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    q = sub.add_parser("quality", help="validate an export or a fixture and publish accepted rows")
    q.add_argument("--student", required=True, choices=[f"S{i:02d}" for i in range(1, 11)])
    q.add_argument("--input", required=True, help="export directory or fixture JSON file")
    q.add_argument("--reference-time", required=True, help="e.g. 2026-09-08T08:00:00Z")
    q.add_argument("--contract", default=str(rules.CONTRACT_PATH))
    q.add_argument("--dry-run", action="store_true", help="check an export without publishing")
    q.add_argument("--fail-before-commit", action="store_true", help="demo: raise right before COMMIT")
    w = sub.add_parser("warehouse", help="load dwh dimensions and facts; --changes applies SCD Type 1/2")
    w.add_argument("--student", required=True, choices=[f"S{i:02d}" for i in range(1, 11)])
    w.add_argument("--changes", help="directory with customers_delta.csv and products_delta.csv")
    args = parser.parse_args(argv)
    return quality(args) if args.command == "quality" else warehouse(args)


if __name__ == "__main__":
    sys.exit(main())
