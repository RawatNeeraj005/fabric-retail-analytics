# Fabric notebook source
# Notebook: nb_10_bronze_olist   Lakehouse: lh_retail (default)
# Lands every table of an Olist SQLite snapshot (Files/landing/olist/<date>/olist.sqlite)
# into bronze Delta tables: one append per table per snapshot, all columns STRING,
# plus _snapshot_date, _source_file, _ingested_at. Idempotent per snapshot.
# NOTE: reference implementation - not executed against a Fabric workspace.

# COMMAND ----------

snapshot_date = "2018-09-01"
source_file = f"/lakehouse/default/Files/landing/olist/{snapshot_date}/olist.sqlite"
run_id = "manual"

# COMMAND ----------

import sqlite3
import pandas as pd
from pyspark.sql import functions as F

TABLES = ["customers", "geolocation", "order_items", "order_payments", "order_reviews", "orders",
          "product_category_name_translation", "products", "sellers", "leads_qualified", "leads_closed"]

# Expected columns (schema verified from the Kaggle page ERD); drift fails fast.
EXPECTED = {
    "orders": ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
               "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"],
    "order_items": ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"],
    "products": ["product_id", "product_category_name", "product_name_lenght", "product_description_lenght",
                 "product_photos_qty", "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"],
}

# COMMAND ----------

con = sqlite3.connect(source_file)
summary = []
for t in TABLES:
    target = f"bronze_{t}"
    if spark.catalog.tableExists(target) and (
            spark.table(target).where(F.col("_snapshot_date") == snapshot_date).limit(1).count() > 0):
        summary.append((t, "skipped", 0))
        continue
    pdf = pd.read_sql_query(f"SELECT * FROM {t}", con, dtype=str)   # all STRING in bronze
    if t in EXPECTED and list(pdf.columns) != EXPECTED[t]:
        raise ValueError(f"Schema drift in {t}: {list(pdf.columns)}")
    sdf = (spark.createDataFrame(pdf.astype(object).where(pdf.notna(), None))
           .withColumn("_snapshot_date", F.lit(snapshot_date).cast("date"))
           .withColumn("_source_file", F.lit(source_file))
           .withColumn("_ingested_at", F.current_timestamp()))
    (sdf.write.format("delta").mode("append")
        .option("mergeSchema", "false")
        .partitionBy("_snapshot_date")
        .saveAsTable(target))
    summary.append((t, "ok", len(pdf)))
con.close()

display(spark.createDataFrame(summary, "table string, status string, rows long"))
