"""Lab 6: show that the warehouse load stops instead of losing facts.

Each scenario runs inside an outer transaction that is ALWAYS rolled back, so validated and dwh stay
exactly as they were (checked afterwards with sql/lab06/01_state.sql).
  1. an already loaded order disappears from validated  -> ORDER_DISAPPEARED
  2. an order points to a customer without a dwh version -> DIMENSION_KEY_NOT_FOUND
Usage: uv run python scripts/lab06/check_stops.py   (DATABASE_URL must be set)
"""

import os
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pipeline.warehouse import WarehouseError, run_warehouse  # noqa: E402

ORDER = "S08-O0000001"


class Undo(Exception):
    pass


def scenario(conn, title: str, prepare_sql: list[str]) -> None:
    try:
        with conn.transaction():
            for sql in prepare_sql:
                conn.execute(sql, (ORDER,))
            try:
                run_warehouse(conn, "S08")
                print(f"{title}: NOT STOPPED (unexpected)")
            except WarehouseError as exc:
                print(f"{title}: stopped with {exc}")
            raise Undo
    except Undo:
        print("  outer transaction rolled back")


def main() -> None:
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        scenario(conn, "1. order disappeared from validated", [
            "DELETE FROM validated.delivery_events WHERE order_id = %s",
            "DELETE FROM validated.order_items WHERE order_id = %s",
            "DELETE FROM validated.orders WHERE order_id = %s",
        ])
        scenario(conn, "2. customer without dwh version", [
            "UPDATE validated.orders SET customer_id = 'S08-C999999' WHERE order_id = %s",
        ])
        still = conn.execute("SELECT count(*), min(customer_id) FROM validated.orders WHERE order_id = %s",
                             (ORDER,)).fetchone()
        print(f"after both scenarios: validated.orders has {still[0]} row for {ORDER}, customer_id {still[1]}")


if __name__ == "__main__":
    main()
