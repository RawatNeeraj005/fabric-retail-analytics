# Fabric notebook source
# Notebook: nb_20_silver_olist   Lakehouse: lh_retail (default)
# Bronze snapshot -> silver: typed columns, latest snapshot per natural key,
# content-hash MERGE (insert new, update changed, soft-delete keys missing from
# the latest full snapshot). Business rules (staging, DQ, star schema) run in
# the Warehouse (src/sql/warehouse) - equivalent SQLite logic is tested locally.
# NOTE: reference implementation - not executed against a Fabric workspace.

# COMMAND ----------

snapshot_date = "2018-09-01"
run_id = "manual"

# COMMAND ----------

from delta.tables import DeltaTable
from pyspark.sql import functions as F

# table -> (natural key, {column: type})  ; untyped columns stay STRING
SPEC = {
    "orders": (["order_id"], {"order_purchase_timestamp": "timestamp", "order_approved_at": "timestamp",
                              "order_delivered_carrier_date": "timestamp", "order_delivered_customer_date": "timestamp",
                              "order_estimated_delivery_date": "timestamp"}),
    "order_items": (["order_id", "order_item_id"], {"order_item_id": "int", "shipping_limit_date": "timestamp",
                                                    "price": "decimal(12,2)", "freight_value": "decimal(12,2)"}),
    "order_payments": (["order_id", "payment_sequential"], {"payment_sequential": "int", "payment_installments": "int",
                                                            "payment_value": "decimal(12,2)"}),
    "order_reviews": (["review_id", "order_id"], {"review_score": "int", "review_creation_date": "timestamp",
                                                  "review_answer_timestamp": "timestamp"}),
    "customers": (["customer_id"], {}),
    "products": (["product_id"], {"product_name_lenght": "int", "product_description_lenght": "int",
                                  "product_photos_qty": "int", "product_weight_g": "int", "product_length_cm": "int",
                                  "product_height_cm": "int", "product_width_cm": "int"}),
    "sellers": (["seller_id"], {}),
    "product_category_name_translation": (["product_category_name"], {}),
    # geolocation has no natural key (many rows per prefix): full replace per snapshot
}

# COMMAND ----------

def build_source(table: str, keys: list, types: dict):
    df = spark.table(f"bronze_{table}").where(F.col("_snapshot_date") == snapshot_date)
    business_cols = [c for c in df.columns if not c.startswith("_")]
    for c, t in types.items():
        df = df.withColumn(c, F.expr(f"try_cast({c} AS {t})"))
    df = (df.withColumn("_row_hash", F.sha2(F.concat_ws("|", *[F.coalesce(F.col(c).cast("string"), F.lit("~"))
                                                               for c in business_cols]), 256))
            .dropDuplicates(keys + ["_row_hash"])
            .withColumn("_is_deleted", F.lit(False))
            .withColumn("_silver_loaded_at", F.current_timestamp()))
    return df.drop("_source_file")


for table, (keys, types) in SPEC.items():
    src = build_source(table, keys, types)
    target = f"silver_{table}"
    if not spark.catalog.tableExists(target):
        src.write.format("delta").saveAsTable(target)
        continue
    cond = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    (DeltaTable.forName(spark, target).alias("t")
        .merge(src.alias("s"), cond)
        .whenMatchedUpdateAll(condition="t._row_hash <> s._row_hash OR t._is_deleted = true")
        .whenNotMatchedInsertAll()
        # full snapshot semantics: keys absent from the latest snapshot are soft-deleted
        .whenNotMatchedBySourceUpdate(condition="t._is_deleted = false",
                                      set={"_is_deleted": "true", "_silver_loaded_at": "current_timestamp()"})
        .execute())

# Geolocation: no key -> atomic overwrite of the table with the latest snapshot
(spark.table("bronze_geolocation").where(F.col("_snapshot_date") == snapshot_date)
     .withColumn("geolocation_lat", F.expr("try_cast(geolocation_lat AS double)"))
     .withColumn("geolocation_lng", F.expr("try_cast(geolocation_lng AS double)"))
     .drop("_source_file")
     .write.format("delta").mode("overwrite").saveAsTable("silver_geolocation"))

# COMMAND ----------

for t in ["silver_orders", "silver_order_items", "silver_order_payments"]:
    spark.sql(f"OPTIMIZE {t}")
