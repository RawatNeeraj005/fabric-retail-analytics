"""
tests/validate.py - runs the SQL layer (src/sql/sqlite/01..04) against a copy of
the synthetic Olist-style sample and asserts the data contract.

Executed for real with Python's built-in sqlite3 (no Fabric involved). pandas is
used only for independent cross-checks of the SQL results.

Run:  python tests/validate.py        (exit code 0 = all checks passed)
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample"
SQL = ROOT / "src" / "sql" / "sqlite"
FILES = ["01_staging.sql", "02_dq_quarantine.sql", "03_star_schema.sql", "04_kpi_views.sql"]
RESULTS: list[tuple[str, bool]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok)))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def run_layer(con: sqlite3.Connection) -> int:
    """Execute all SQL files; return rows written by the load statements."""
    before = con.total_changes
    for f in FILES:
        con.executescript((SQL / f).read_text(encoding="utf-8"))
    con.commit()
    return con.total_changes - before


def q(con, sql: str):
    return con.execute(sql).fetchone()[0]


def digest(folder: Path) -> str:
    """Hash the sample's *content*: CSV/JSON bytes, plus the SQLite tables' rows.

    The .sqlite file is compared logically (via iterdump), not byte for byte: SQLite
    page headers (change counter, library version) can differ between regenerations
    even when every table holds identical data.
    """
    h = hashlib.sha256()
    for p in sorted(folder.glob("*")):
        h.update(p.name.encode())
        if p.suffix == ".sqlite":
            con = sqlite3.connect(p)
            try:
                for line in con.iterdump():
                    h.update(line.encode())
            finally:
                con.close()
        else:
            h.update(p.read_bytes())
    return h.hexdigest()


def main() -> int:
    before = digest(SAMPLE)
    subprocess.run([sys.executable, str(ROOT / "data" / "generate_sample.py")], check=True, capture_output=True)
    check("generator is deterministic (seeded)", digest(SAMPLE) == before)
    manifest = json.loads((SAMPLE / "dq_injection_manifest.json").read_text())

    tmp = ROOT / "tests" / "_tmp"
    tmp.mkdir(exist_ok=True)
    db = tmp / "olist_validate.sqlite"
    shutil.copy(SAMPLE / "olist_sample.sqlite", db)
    con = sqlite3.connect(db)

    # ---------------------------------------------------------- first load
    written = run_layer(con)
    print(f"\nfirst load wrote {written} rows")
    rc = manifest["row_counts"]

    # DQ register catches every injected defect
    for rule, key in [("ORPHAN_ORDER_ITEM", "ORPHAN_ORDER_ITEMS"), ("NON_POSITIVE_PRICE", "NON_POSITIVE_PRICE"),
                      ("DELIVERED_WITHOUT_DATE", "DELIVERED_WITHOUT_DATE"), ("PAYMENT_MISMATCH", "PAYMENT_MISMATCH_EXPECTED"),
                      ("PRODUCT_NULL_CATEGORY", "PRODUCT_NULL_CATEGORY"), ("DUPLICATE_REVIEW", "DUPLICATE_REVIEW_ROWS")]:
        got = q(con, f"SELECT COUNT(*) FROM dq_quarantine WHERE rule_id = '{rule}'")
        check(f"DQ rule {rule} catches injected defect", got == manifest[key], f"expected {manifest[key]}, got {got}")
    check("missing translation detected (pet_shop)",
          q(con, "SELECT COUNT(DISTINCT detail) FROM dq_quarantine WHERE rule_id='MISSING_TRANSLATION'") == 1)

    # Grain and reconciliation
    n_items_src = rc["order_items"]
    n_fact_items = q(con, "SELECT COUNT(*) FROM fact_order_item")
    check("fact_order_item = source items - quarantined items",
          n_fact_items == n_items_src - manifest["ORPHAN_ORDER_ITEMS"] - manifest["NON_POSITIVE_PRICE"],
          f"{n_items_src} - 2 = {n_fact_items}")
    check("fact_order = one row per source order", q(con, "SELECT COUNT(*) FROM fact_order") == rc["orders"])
    check("dim_customer grain = distinct customer_unique_id",
          q(con, "SELECT COUNT(*) FROM dim_customer") == q(con, "SELECT COUNT(DISTINCT customer_unique_id) FROM customers"))
    check("stg_geolocation = one row per zip prefix",
          q(con, "SELECT COUNT(*) FROM stg_geolocation") == manifest["GEO_DISTINCT_PREFIXES"])
    check("stg_order_reviews removes the duplicate row",
          q(con, "SELECT COUNT(*) FROM stg_order_reviews") == rc["order_reviews"] - manifest["DUPLICATE_REVIEW_ROWS"])
    check("order revenue reconciles to item fact", abs(
        q(con, "SELECT SUM(items_revenue) FROM fact_order") - q(con, "SELECT SUM(price) FROM fact_order_item")) < 0.01)
    check("gross profit = price - est_cogs on every item",
          q(con, "SELECT COUNT(*) FROM fact_order_item WHERE ABS(gross_profit - (price - est_cogs)) > 0.005") == 0)
    check("no orphan foreign keys in facts", q(con, """
        SELECT COUNT(*) FROM fact_order_item f
        LEFT JOIN dim_product p ON p.product_key = f.product_key
        LEFT JOIN dim_customer c ON c.customer_key = f.customer_key
        LEFT JOIN dim_seller s ON s.seller_key = f.seller_key
        LEFT JOIN dim_date d ON d.date_key = f.purchase_date_key
        WHERE p.product_key IS NULL OR c.customer_key IS NULL OR s.seller_key IS NULL OR d.date_key IS NULL""") == 0)
    check("payments reconcile except the flagged mismatch", q(con, """
        SELECT COUNT(*) FROM fact_order WHERE item_count > 0 AND dq_payment_mismatch = 0
          AND ABS(payment_value - (items_revenue + freight_value)) > 1.0""") == 0)
    check("delivered-without-date order excluded from delivery KPIs", q(con, """
        SELECT COUNT(*) FROM fact_order f JOIN dq_quarantine q ON q.record_key = f.order_id
        WHERE q.rule_id = 'DELIVERED_WITHOUT_DATE' AND f.is_delivery_measurable = 1""") == 0)

    # KPI views
    m = con.execute("SELECT SUM(orders), SUM(revenue), SUM(gross_profit) FROM vw_kpi_monthly").fetchone()
    check("monthly KPI view reconciles to fact (valid sales)",
          abs(m[1] - q(con, "SELECT SUM(price) FROM fact_order_item WHERE is_valid_sale = 1")) < 0.05)
    check("cohort sizes sum to customers with a valid order", q(con, """
        SELECT SUM(cohort_size) FROM (SELECT DISTINCT cohort_month, cohort_size FROM vw_cohort_retention)""")
          == q(con, "SELECT COUNT(DISTINCT customer_key) FROM fact_order WHERE is_valid_sale = 1"))
    check("month-0 retention is 100% for every cohort",
          q(con, "SELECT COUNT(*) FROM vw_cohort_retention WHERE months_since_first = 0 AND retention_pct <> 1") == 0)
    check("every buying customer gets exactly one RFM segment", q(con, "SELECT COUNT(*) FROM vw_customer_rfm")
          == q(con, "SELECT COUNT(DISTINCT customer_key) FROM fact_order WHERE is_valid_sale = 1")
          and q(con, "SELECT COUNT(*) FROM vw_customer_rfm WHERE rfm_segment IS NULL") == 0)
    check("top-products revenue shares sum to 1",
          abs(q(con, "SELECT SUM(revenue_share) FROM vw_top_products") - 1.0) < 0.01)

    # Independent pandas cross-checks (no SQL)
    o = pd.read_csv(SAMPLE / "orders.csv")
    i = pd.read_csv(SAMPLE / "order_items.csv")
    c = pd.read_csv(SAMPLE / "customers.csv")
    valid = o[~o["order_status"].isin(["canceled", "unavailable"])]
    vi = i[i["order_id"].isin(valid["order_id"]) & (i["price"] > 0)]
    pd_rev = round(float(vi["price"].sum()), 2)
    sql_rev = round(float(m[1]), 2)
    check("pandas recompute: revenue", abs(pd_rev - sql_rev) < 0.05, f"pandas {pd_rev} vs sql {sql_rev}")
    pd_aov = pd_rev / len(valid)
    sql_aov = sql_rev / m[0]
    check("pandas recompute: AOV", abs(pd_aov - sql_aov) < 0.01, f"pandas {pd_aov:.2f} vs sql {sql_aov:.2f}")
    dl = o[(o["order_status"] == "delivered") & o["order_delivered_customer_date"].notna()]
    pd_ot = (pd.to_datetime(dl["order_delivered_customer_date"]).dt.normalize()
             <= pd.to_datetime(dl["order_estimated_delivery_date"]).dt.normalize()).mean()
    sql_ot = q(con, "SELECT 1.0 * SUM(on_time_orders) / SUM(delivered_orders) FROM vw_delivery_performance")
    check("pandas recompute: on-time delivery %", abs(pd_ot - sql_ot) < 1e-9, f"pandas {pd_ot:.4f} vs sql {sql_ot:.4f}")
    persons = c.merge(valid, on="customer_id")["customer_unique_id"]
    repeat_pd = (persons.value_counts() > 1).mean()
    repeat_sql = q(con, "SELECT AVG(CASE WHEN orders > 1 THEN 1.0 ELSE 0 END) FROM vw_customer_clv")
    check("pandas recompute: repeat-customer rate", abs(repeat_pd - repeat_sql) < 1e-9,
          f"pandas {repeat_pd:.4f} vs sql {repeat_sql:.4f}")

    # ------------------------------------------------- idempotent re-run
    keys_before = con.execute("SELECT customer_unique_id, customer_key FROM dim_customer ORDER BY 1").fetchall()
    rewritten = run_layer(con)
    check("idempotent re-run writes 0 rows", rewritten == 0, f"rows written = {rewritten}")

    # ------------------------------------------------- incremental batch
    # A shipped order gets delivered; 3 new orders arrive (one from an existing person).
    shipped = con.execute("SELECT order_id, order_purchase_timestamp FROM orders WHERE order_status='shipped' LIMIT 1").fetchone()
    con.execute("""UPDATE orders SET order_status='delivered',
                   order_delivered_customer_date = datetime(order_purchase_timestamp, '+9 days')
                   WHERE order_id = ?""", (shipped[0],))
    existing_person = keys_before[0][0]
    template = con.execute("SELECT * FROM customers LIMIT 1").fetchone()
    prod, sell = con.execute("SELECT product_id FROM products LIMIT 1").fetchone()[0], \
        con.execute("SELECT seller_id FROM sellers LIMIT 1").fetchone()[0]
    for n in range(3):
        cid, oid = f"newcust{n:029d}", f"neworder{n:028d}"
        person = existing_person if n == 0 else f"newperson{n:027d}"
        con.execute("INSERT INTO customers VALUES (?,?,?,?,?)", (cid, person, template[2], template[3], template[4]))
        con.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)",
                    (oid, cid, "delivered", "2018-09-10 10:00:00", "2018-09-10 11:00:00", "2018-09-11 09:00:00",
                     "2018-09-15 15:00:00", "2018-09-30 00:00:00"))
        con.execute("INSERT INTO order_items VALUES (?,?,?,?,?,?,?)", (oid, 1, prod, sell, "2018-09-16 00:00:00", 100.0, 15.0))
        con.execute("INSERT INTO order_payments VALUES (?,?,?,?,?)", (oid, 1, "credit_card", 1, 115.0))
    con.commit()
    run_layer(con)
    check("incremental: 3 new orders appended", q(con, "SELECT COUNT(*) FROM fact_order") == rc["orders"] + 3)
    check("incremental: shipped order updated to delivered in place",
          q(con, f"SELECT order_status || is_delivery_measurable FROM fact_order WHERE order_id = '{shipped[0]}'") == "delivered1")
    keys_after = dict(con.execute("SELECT customer_unique_id, customer_key FROM dim_customer").fetchall())
    check("incremental: existing customer surrogate keys unchanged", all(keys_after[k] == v for k, v in keys_before))
    check("incremental: returning person's new order is order number > 1", q(con, """
        SELECT customer_order_number FROM fact_order WHERE order_id = 'neworder0000000000000000000000000000'""") > 1)
    check("incremental: 2 new persons added to dim_customer", len(keys_after) == len(keys_before) + 2)

    # ------------------------------------------------- KPI summary
    k = con.execute("""SELECT SUM(orders), SUM(revenue), SUM(gross_profit),
                              SUM(revenue) / SUM(orders), SUM(gross_profit) / SUM(revenue) FROM vw_kpi_monthly""").fetchone()
    ot = q(con, "SELECT 1.0 * SUM(on_time_orders) / SUM(delivered_orders) FROM vw_delivery_performance")
    seg = con.execute("SELECT rfm_segment, COUNT(*) FROM vw_customer_rfm GROUP BY 1 ORDER BY 2 DESC").fetchall()
    clv = con.execute("SELECT ROUND(AVG(historical_clv_gp), 2), ROUND(AVG(predicted_clv_24m_gp), 2) FROM vw_customer_clv").fetchone()
    top = con.execute("SELECT category_en, revenue FROM vw_top_products WHERE revenue_rank = 1").fetchone()
    print("\nKPI summary on the SYNTHETIC sample (after incremental batch):")
    print(f"  orders={k[0]} revenue={k[1]:.2f} gross_profit={k[2]:.2f} AOV={k[3]:.2f} GP margin={k[4]:.1%}")
    print(f"  on-time delivery={ot:.1%}  avg historical CLV (GP)={clv[0]}  avg predicted 24m CLV (GP)={clv[1]}")
    print(f"  top product category={top[0]} ({top[1]})  RFM segments={seg}")

    con.close()
    shutil.rmtree(tmp)
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed at {datetime.now():%Y-%m-%d %H:%M:%S}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
