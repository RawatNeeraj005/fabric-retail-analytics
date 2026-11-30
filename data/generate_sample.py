"""
Seeded generator for the SYNTHETIC Olist-style sample used by this repository.

Nothing here is real data. Table and column names follow the SQLite database
published on Kaggle as `terencicp/e-commerce-dataset-by-olist-as-an-sqlite-database`
(file `olist.sqlite`). Schema verified from the ERD image on the Kaggle page,
including the source spellings `product_name_lenght` / `product_description_lenght`.

Outputs (data/sample/):
  olist_sample.sqlite    - all 11 tables, TEXT timestamps like the source
  <table>.csv            - one CSV per table (same content, for Fabric upload)
  dq_injection_manifest.json - defects injected on purpose, asserted by tests/validate.py

Olist modelling facts reproduced on purpose:
  - customers.customer_id is one row PER ORDER; customer_unique_id is the person
  - an order can have several items (order_item_id 1..n) and several payments
  - geolocation has many rows per zip prefix (must be de-duplicated)

Usage:  python data/generate_sample.py
"""
import csv
import json
import random
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path

SEED = 20180901
OUT = Path(__file__).resolve().parent / "sample"
N_PERSONS = 140
N_ORDERS = 190

STATES = {"SP": ["sao paulo", "campinas", "santos"], "RJ": ["rio de janeiro", "niteroi"],
          "MG": ["belo horizonte", "uberlandia"], "RS": ["porto alegre"], "PR": ["curitiba"],
          "BA": ["salvador"], "SC": ["florianopolis"]}
STATE_W = {"SP": 42, "RJ": 13, "MG": 12, "RS": 6, "PR": 6, "BA": 4, "SC": 4}
CATEGORIES = [  # (portuguese, english, typical price)
    ("cama_mesa_banho", "bed_bath_table", 90), ("beleza_saude", "health_beauty", 120),
    ("esporte_lazer", "sports_leisure", 110), ("moveis_decoracao", "furniture_decor", 140),
    ("informatica_acessorios", "computers_accessories", 160), ("utilidades_domesticas", "housewares", 80),
    ("relogios_presentes", "watches_gifts", 200), ("telefonia", "telephony", 70),
    ("ferramentas_jardim", "garden_tools", 100), ("automotivo", "auto", 130),
    ("brinquedos", "toys", 85), ("cool_stuff", "cool_stuff", 170),
    ("perfumaria", "perfumery", 95), ("bebes", "baby", 115),
    ("eletronicos", "electronics", 60), ("pet_shop", None, 75),  # pet_shop: no translation row on purpose
]
STATUS_W = {"delivered": 88, "shipped": 4, "canceled": 3, "unavailable": 2, "invoiced": 1,
            "processing": 1, "approved": 1}
PAYMENT_W = {"credit_card": 74, "boleto": 19, "voucher": 5, "debit_card": 2}


def hexid(rng: random.Random) -> str:
    return uuid.UUID(int=rng.getrandbits(128)).hex


def ts(d: datetime | None) -> str | None:
    return d.strftime("%Y-%m-%d %H:%M:%S") if d else None


def pick(rng, weights: dict):
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def main() -> None:
    rng = random.Random(SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {}

    # ---- geography / geolocation ---------------------------------------
    zips = []
    for st, cities in STATES.items():
        for city in cities:
            for _ in range(3):
                zips.append((f"{rng.randint(1000, 99999):05d}", city, st))
    geolocation = []
    for z, city, st in zips:
        for _ in range(rng.randint(1, 3)):     # many rows per prefix, like the source
            geolocation.append({"geolocation_zip_code_prefix": z,
                                "geolocation_lat": round(-23.5 + rng.uniform(-8, 8), 6),
                                "geolocation_lng": round(-46.6 + rng.uniform(-6, 6), 6),
                                "geolocation_city": city, "geolocation_state": st})
    zip_by_state = {}
    for z in zips:
        zip_by_state.setdefault(z[2], []).append(z)

    def rand_zip():
        st = pick(rng, STATE_W)
        return rng.choice(zip_by_state[st])

    # ---- sellers, products, translation --------------------------------
    sellers = []
    for _ in range(22):
        z, city, st = rand_zip()
        sellers.append({"seller_id": hexid(rng), "seller_zip_code_prefix": z, "seller_city": city, "seller_state": st})

    products = []
    for _ in range(55):
        cat = rng.choice(CATEGORIES)
        products.append({
            "product_id": hexid(rng), "product_category_name": cat[0],
            "product_name_lenght": rng.randint(20, 60), "product_description_lenght": rng.randint(100, 2000),
            "product_photos_qty": rng.randint(1, 6), "product_weight_g": rng.choice([150, 300, 500, 800, 1200, 2500]),
            "product_length_cm": rng.randint(16, 60), "product_height_cm": rng.randint(2, 40),
            "product_width_cm": rng.randint(11, 45), "_base_price": cat[2]})
    products[7]["product_category_name"] = None          # null category, like ~1.8% of source products
    manifest["PRODUCT_NULL_CATEGORY"] = 1
    translation = [{"product_category_name": c[0], "product_category_name_english": c[1]}
                   for c in CATEGORIES if c[1] is not None]
    manifest["CATEGORY_WITHOUT_TRANSLATION"] = "pet_shop"

    # ---- persons -> orders (customer_id per order) ----------------------
    persons = []
    for _ in range(N_PERSONS):
        persons.append({"customer_unique_id": hexid(rng), "home": rand_zip()})
    repeaters = rng.sample(persons, 18)                  # ~13% repeat buyers

    customers, orders, items, payments, reviews = [], [], [], [], []
    start = datetime(2017, 1, 5)
    order_people = persons[:] + repeaters + rng.sample(repeaters, 6)
    order_people = order_people[:N_ORDERS] if len(order_people) >= N_ORDERS else order_people
    while len(order_people) < N_ORDERS:
        order_people.append(rng.choice(persons))
    rng.shuffle(order_people)

    for person in order_people:
        cust_id = hexid(rng)
        z, city, st = person["home"]
        customers.append({"customer_id": cust_id, "customer_unique_id": person["customer_unique_id"],
                          "customer_zip_code_prefix": z, "customer_city": city, "customer_state": st})
        purchase = start + timedelta(days=rng.randint(0, 600), hours=rng.randint(7, 23), minutes=rng.randint(0, 59))
        status = pick(rng, STATUS_W)
        approved = purchase + timedelta(hours=rng.uniform(0.2, 30)) if status != "created" else None
        carrier = cust_date = None
        est = purchase + timedelta(days=rng.randint(18, 35))
        if status in ("delivered", "shipped"):
            carrier = approved + timedelta(days=rng.uniform(1, 5))
        if status == "delivered":
            transit = rng.uniform(3, 14) if st == "SP" else rng.uniform(7, 30)
            cust_date = carrier + timedelta(days=transit)
        order_id = hexid(rng)
        orders.append({"order_id": order_id, "customer_id": cust_id, "order_status": status,
                       "order_purchase_timestamp": ts(purchase), "order_approved_at": ts(approved),
                       "order_delivered_carrier_date": ts(carrier), "order_delivered_customer_date": ts(cust_date),
                       "order_estimated_delivery_date": ts(est.replace(hour=0, minute=0, second=0))})
        n_items = rng.choices([1, 2, 3], weights=[85, 11, 4])[0]
        order_total = 0.0
        seller = rng.choice(sellers)
        for k in range(1, n_items + 1):
            p = rng.choice(products)
            price = round(max(9.9, rng.gauss(p["_base_price"], p["_base_price"] * 0.35)), 2)
            freight = round(rng.uniform(7, 35) + (0 if st == "SP" else 8), 2)
            items.append({"order_id": order_id, "order_item_id": k, "product_id": p["product_id"],
                          "seller_id": seller["seller_id"], "shipping_limit_date": ts(purchase + timedelta(days=6)),
                          "price": price, "freight_value": freight})
            order_total += price + freight
        order_total = round(order_total, 2)
        ptype = pick(rng, PAYMENT_W)
        if ptype == "voucher" and order_total > 40:          # voucher + card split, sequential payments
            v = round(min(order_total * 0.3, 50.0), 2)
            payments.append({"order_id": order_id, "payment_sequential": 1, "payment_type": "voucher",
                             "payment_installments": 1, "payment_value": v})
            payments.append({"order_id": order_id, "payment_sequential": 2, "payment_type": "credit_card",
                             "payment_installments": rng.choice([1, 2, 3]), "payment_value": round(order_total - v, 2)})
        else:
            inst = rng.choice([1, 1, 2, 3, 4, 6, 10]) if ptype == "credit_card" else 1
            payments.append({"order_id": order_id, "payment_sequential": 1, "payment_type": ptype,
                             "payment_installments": inst, "payment_value": order_total})
        if status == "delivered" or rng.random() < 0.3:
            late = cust_date is not None and cust_date > est
            score = rng.choices([1, 2, 3, 4, 5], weights=[35, 15, 20, 15, 15] if late else [5, 3, 8, 20, 64])[0]
            created = (cust_date or purchase + timedelta(days=20)) + timedelta(days=1)
            reviews.append({"review_id": hexid(rng), "order_id": order_id, "review_score": score,
                            "review_comment_title": None, "review_comment_message": None,
                            "review_creation_date": ts(created.replace(hour=0, minute=0, second=0)),
                            "review_answer_timestamp": ts(created + timedelta(days=rng.uniform(0.5, 4)))})

    # ---- injected defects ------------------------------------------------
    delivered = [o for o in orders if o["order_status"] == "delivered"]
    delivered[3]["order_delivered_customer_date"] = None   # delivered without delivery date
    manifest["DELIVERED_WITHOUT_DATE"] = 1
    target = delivered[5]["order_id"]
    for p in payments:                                     # payment total off by 25.00
        if p["order_id"] == target:
            p["payment_value"] = round(p["payment_value"] + 25.0, 2)
            break
    manifest["PAYMENT_MISMATCH_ORDERS"] = 1
    items.append({"order_id": hexid(rng), "order_item_id": 1, "product_id": products[0]["product_id"],
                  "seller_id": sellers[0]["seller_id"], "shipping_limit_date": "2017-06-01 00:00:00",
                  "price": 49.9, "freight_value": 12.0})        # orphan item (order not in orders)
    manifest["ORPHAN_ORDER_ITEMS"] = 1
    items[10]["price"] = 0.0                               # zero price
    manifest["NON_POSITIVE_PRICE"] = 1
    reviews.append(dict(reviews[2]))                        # duplicate review row
    manifest["DUPLICATE_REVIEW_ROWS"] = 1
    # Expected PAYMENT_MISMATCH hits = injected mismatch + any order whose item was zero-priced
    # (payment still reflects the original price). Computed, not hard-coded.
    order_ids = {o["order_id"] for o in orders}
    billed, paid = {}, {}
    for it in items:
        if it["order_id"] in order_ids:
            billed[it["order_id"]] = billed.get(it["order_id"], 0.0) + it["price"] + it["freight_value"]
    for p in payments:
        paid[p["order_id"]] = paid.get(p["order_id"], 0.0) + p["payment_value"]
    manifest["PAYMENT_MISMATCH_EXPECTED"] = sum(1 for k in billed if abs(paid.get(k, 0.0) - billed[k]) > 1.0)
    manifest["GEO_ROWS"] = len(geolocation)
    manifest["GEO_DISTINCT_PREFIXES"] = len({g["geolocation_zip_code_prefix"] for g in geolocation})

    # ---- marketing funnel (schema fidelity; not used by KPIs) -----------
    leads_q, leads_c = [], []
    for i in range(36):
        mql = hexid(rng)
        first = start + timedelta(days=rng.randint(0, 500))
        leads_q.append({"mql_id": mql, "first_contact_date": first.strftime("%Y-%m-%d"),
                        "landing_page_id": hexid(rng), "origin": rng.choice(["organic_search", "paid_search", "social", "email", "direct_traffic"])})
        if i < 12:
            leads_c.append({"mql_id": mql, "seller_id": sellers[i]["seller_id"], "sdr_id": hexid(rng), "sr_id": hexid(rng),
                            "won_date": ts(first + timedelta(days=rng.randint(5, 60))),
                            "business_segment": rng.choice(["home_decor", "health_beauty", "car_accessories"]),
                            "lead_type": rng.choice(["online_medium", "industry", "offline"]),
                            "lead_behaviour_profile": rng.choice(["cat", "eagle", "wolf", "shark", None]),
                            "has_company": None, "has_gtin": None, "average_stock": None,
                            "business_type": rng.choice(["reseller", "manufacturer"]),
                            "declared_product_catalog_size": None, "declared_monthly_revenue": 0.0})

    for p in products:
        p.pop("_base_price")
    tables = {
        "customers": customers, "geolocation": geolocation, "order_items": items, "order_payments": payments,
        "order_reviews": reviews, "orders": orders, "product_category_name_translation": translation,
        "products": products, "sellers": sellers, "leads_qualified": leads_q, "leads_closed": leads_c,
    }
    db_path = OUT / "olist_sample.sqlite"
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    for name, rows in tables.items():
        cols = list(rows[0])
        types = {c: ("REAL" if isinstance(rows[0][c], float) else "INTEGER" if isinstance(rows[0][c], int) else "TEXT")
                 for c in cols}
        con.execute(f"CREATE TABLE {name} ({', '.join(f'{c} {types[c]}' for c in cols)})")
        con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(cols))})",
                        [tuple(r[c] for c in cols) for r in rows])
        with open(OUT / f"{name}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    con.commit()
    con.close()
    manifest.update({"seed": SEED, "row_counts": {k: len(v) for k, v in tables.items()}})
    (OUT / "dq_injection_manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
