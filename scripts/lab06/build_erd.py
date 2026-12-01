"""Draws docs/lab06/erd.png: star schema of dwh (2 facts share 4 dimensions).

Columns are taken from lab06/06_schema.sql (PK / FK marks are written by hand from that DDL).
Usage: uv run python scripts/lab06/build_erd.py
"""

from pathlib import Path

import matplotlib.patches as patches
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Liberation Sans", "sans-serif"]

TABLES = {
    "dim_customer\n(SCD Type 2: city)": ((0.2, 6.2), [
        ("customer_key", "PK"), ("customer_id", "BK"), ("full_name", ""), ("city", ""),
        ("valid_from", ""), ("valid_to", ""), ("is_current", "")]),
    "dim_merchant": ((0.2, 2.2), [("merchant_key", "PK"), ("merchant_id", "BK"), ("merchant_name", ""), ("city", "")]),
    "dim_date": ((5.6, 0.1), [("date_key (date)", "PK"), ("calendar_year", ""), ("calendar_month", ""), ("day_of_month", "")]),
    "dim_product\n(SCD Type 1: price, is_active)": ((10.9, 2.0), [
        ("product_key", "PK"), ("product_id", "BK"), ("merchant_id", ""), ("product_name", ""),
        ("unit_price_uah", ""), ("is_active", ""), ("source_version_at", "")]),
    "fact_orders\ngrain: 1 order": ((4.1, 5.0), [
        ("order_id", "PK"), ("customer_key", "FK"), ("merchant_key", "FK"), ("date_key", "FK"),
        ("created_at, order_status", ""), ("currency", ""), ("subtotal, fee, discount", ""), ("total_amount", ""),
        ("warehouse_modified_at", "")]),
    "fact_order_items\ngrain: 1 order item": ((7.6, 5.0), [
        ("order_item_id", "PK"), ("order_id", "FK"), ("customer_key", "FK"), ("merchant_key", "FK"),
        ("product_key", "FK"), ("date_key", "FK"), ("quantity, unit_price", ""), ("line_discount, line_total", ""),
        ("currency", "")]),
}
W, ROW, HEAD = 3.1, 0.34, 0.75
BADGE = {"PK": "#b45309", "FK": "#1d4ed8", "BK": "#047857"}


def box(ax, name, x, y, cols):
    h = HEAD + ROW * len(cols) + 0.1
    ax.add_patch(patches.FancyBboxPatch((x, y), W, h, boxstyle="round,pad=0.02,rounding_size=0.06",
                                        facecolor="#ffffff", edgecolor="#64748b", linewidth=1.2))
    ax.add_patch(patches.FancyBboxPatch((x, y + h - HEAD), W, HEAD, boxstyle="round,pad=0.02,rounding_size=0.06",
                                        facecolor="#1e293b", edgecolor="#1e293b"))
    ax.text(x + W / 2, y + h - HEAD / 2, name, color="white", fontsize=9, weight="bold", ha="center", va="center")
    for i, (col, mark) in enumerate(cols):
        cy = y + h - HEAD - ROW * (i + 0.5) - 0.05
        if mark:
            ax.text(x + 0.12, cy, mark, fontsize=7, weight="bold", color=BADGE[mark], va="center")
        ax.text(x + 0.55, cy, col, fontsize=8.2, va="center", color="#0f172a")
    return {"x": x, "y": y, "h": h}


def link(ax, a, b, label="", rad=0.0, at=None):
    ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-|>", color="#475569", lw=1.1,
                                                    connectionstyle=f"arc3,rad={rad}"))
    if label:
        x, y = at or ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 0.12)
        ax.text(x, y, label, fontsize=7.5, color="#475569", ha="center",
                bbox=dict(facecolor="white", edgecolor="none", pad=0.5))


fig, ax = plt.subplots(figsize=(14, 9), dpi=200)
ax.set_xlim(0, 14.2)
ax.set_ylim(0, 10.4)
ax.axis("off")
pos = {name.split("\n")[0]: box(ax, name, *xy, cols) for name, (xy, cols) in TABLES.items()}

fo, fi = pos["fact_orders"], pos["fact_order_items"]
dc, dm, dd, dp = pos["dim_customer"], pos["dim_merchant"], pos["dim_date"], pos["dim_product"]
link(ax, (fo["x"], fo["y"] + fo["h"] - 1.4), (dc["x"] + W, dc["y"] + 1.2), "customer_key")
link(ax, (fo["x"], fo["y"] + 0.8), (dm["x"] + W, dm["y"] + 1.2), "merchant_key")
link(ax, (fo["x"] + 1.2, fo["y"]), (dd["x"] + 0.6, dd["y"] + dd["h"]), "date_key", at=(5.95, 2.55))
link(ax, (fi["x"], fi["y"] + fi["h"] - 1.1), (fo["x"] + W, fo["y"] + fo["h"] - 1.1), "order_id")
link(ax, (fi["x"] + W, fi["y"] + 1.0), (dp["x"] + 1.0, dp["y"] + dp["h"]), "product_key")
link(ax, (fi["x"] + 1.6, fi["y"]), (dd["x"] + 2.4, dd["y"] + dd["h"]), "date_key")
link(ax, (fi["x"] + 0.6, fi["y"]), (dm["x"] + W, dm["y"] + 0.5), "merchant_key", at=(7.35, 4.55))
link(ax, (fi["x"] + 1.5, fi["y"] + fi["h"]), (dc["x"] + W, dc["y"] + dc["h"] - 0.3), "customer_key", rad=0.25,
     at=(6.4, 9.62))
ax.text(0.2, 10.15, "CityFlow DWH (schema dwh): 2 facts share dimensions customer, merchant, date; items also use product",
        fontsize=10, weight="bold", color="#0f172a")
ax.text(0.2, 0.15, "PK — primary key · FK — foreign key · BK — business key from the source", fontsize=8, color="#475569")
out = ROOT / "docs" / "lab06" / "erd.png"
fig.savefig(out, bbox_inches="tight", facecolor="white")
print(f"Written {out.relative_to(ROOT)}")
