/* =============================================================================
   01_staging.sql  - Fabric Warehouse wh_retail (T-SQL)
   Staging views over the silver lakehouse tables (cross-database query on
   lh_retail's SQL analytics endpoint). Same rules as src/sql/sqlite/01_staging.sql,
   which IS executed by tests/validate.py.
   STATUS: reference T-SQL, not executed (no Fabric workspace in this repo).
   Fabric Warehouse: VARCHAR only, DATETIME2(6), PK NONCLUSTERED NOT ENFORCED.
   ============================================================================= */

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'stg') EXEC('CREATE SCHEMA stg');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'dw')  EXEC('CREATE SCHEMA dw');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'rpt') EXEC('CREATE SCHEMA rpt');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'etl') EXEC('CREATE SCHEMA etl');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'dq')  EXEC('CREATE SCHEMA dq');
GO

CREATE OR ALTER VIEW stg.orders AS
SELECT
    o.order_id,
    o.customer_id,
    LOWER(TRIM(o.order_status))                                         AS order_status,
    CAST(o.order_purchase_timestamp AS DATETIME2(6))                    AS purchase_ts,
    CAST(o.order_purchase_timestamp AS DATE)                            AS purchase_date,
    CAST(o.order_approved_at AS DATETIME2(6))                           AS approved_ts,
    CAST(o.order_delivered_carrier_date AS DATETIME2(6))                AS delivered_carrier_ts,
    CAST(o.order_delivered_customer_date AS DATETIME2(6))               AS delivered_customer_ts,
    CAST(o.order_estimated_delivery_date AS DATE)                       AS estimated_delivery_date,
    CASE WHEN LOWER(o.order_status) IN ('canceled', 'unavailable') THEN 0 ELSE 1 END AS is_valid_sale,
    CASE WHEN LOWER(o.order_status) = 'delivered' AND o.order_delivered_customer_date IS NULL
         THEN 1 ELSE 0 END                                              AS dq_delivered_without_date,
    o._ingested_at
FROM lh_retail.dbo.silver_orders AS o;
GO

CREATE OR ALTER VIEW stg.customers AS
SELECT customer_id, customer_unique_id,
       RIGHT('00000' + CAST(customer_zip_code_prefix AS VARCHAR(5)), 5) AS zip_prefix,
       LOWER(TRIM(customer_city)) AS city, UPPER(TRIM(customer_state)) AS state
FROM lh_retail.dbo.silver_customers;
GO

CREATE OR ALTER VIEW stg.order_items AS
SELECT i.order_id, CAST(i.order_item_id AS INT) AS order_item_id, i.product_id, i.seller_id,
       CAST(i.shipping_limit_date AS DATETIME2(6)) AS shipping_limit_ts,
       CAST(i.price AS DECIMAL(12,2)) AS price, CAST(i.freight_value AS DECIMAL(12,2)) AS freight_value,
       CASE WHEN o.order_id IS NULL THEN 1 ELSE 0 END AS dq_orphan,
       CASE WHEN i.price <= 0 THEN 1 ELSE 0 END AS dq_non_positive_price
FROM lh_retail.dbo.silver_order_items i
LEFT JOIN lh_retail.dbo.silver_orders o ON o.order_id = i.order_id;
GO

CREATE OR ALTER VIEW stg.order_payments AS
SELECT order_id, CAST(payment_sequential AS INT) AS payment_sequential, LOWER(TRIM(payment_type)) AS payment_type,
       CAST(payment_installments AS INT) AS payment_installments, CAST(payment_value AS DECIMAL(12,2)) AS payment_value
FROM lh_retail.dbo.silver_order_payments;
GO

CREATE OR ALTER VIEW stg.order_reviews AS
SELECT review_id, order_id, review_score, review_creation_date, review_answer_timestamp
FROM (
    SELECT r.*, ROW_NUMBER() OVER (PARTITION BY r.review_id, r.order_id ORDER BY r.review_answer_timestamp DESC) AS rn
    FROM lh_retail.dbo.silver_order_reviews r
) x
WHERE rn = 1;
GO

CREATE OR ALTER VIEW stg.products AS
SELECT p.product_id,
       COALESCE(p.product_category_name, 'unknown')                                   AS category_pt,
       COALESCE(t.product_category_name_english, p.product_category_name, 'unknown')  AS category_en,
       p.product_name_lenght AS product_name_length, p.product_description_lenght AS product_description_length,
       p.product_photos_qty, p.product_weight_g, p.product_length_cm, p.product_height_cm, p.product_width_cm
FROM lh_retail.dbo.silver_products p
LEFT JOIN lh_retail.dbo.silver_product_category_name_translation t
       ON t.product_category_name = p.product_category_name;
GO

CREATE OR ALTER VIEW stg.sellers AS
SELECT seller_id, RIGHT('00000' + CAST(seller_zip_code_prefix AS VARCHAR(5)), 5) AS zip_prefix,
       LOWER(TRIM(seller_city)) AS city, UPPER(TRIM(seller_state)) AS state
FROM lh_retail.dbo.silver_sellers;
GO

CREATE OR ALTER VIEW stg.geolocation AS
WITH g AS (
    SELECT RIGHT('00000' + CAST(geolocation_zip_code_prefix AS VARCHAR(5)), 5) AS zip_prefix,
           geolocation_lat, geolocation_lng,
           LOWER(TRIM(geolocation_city)) AS city, UPPER(TRIM(geolocation_state)) AS state
    FROM lh_retail.dbo.silver_geolocation
), m AS (
    SELECT zip_prefix, city, state,
           ROW_NUMBER() OVER (PARTITION BY zip_prefix ORDER BY COUNT(*) DESC, city, state) AS rn
    FROM g GROUP BY zip_prefix, city, state
)
SELECT g.zip_prefix, CAST(AVG(g.geolocation_lat) AS DECIMAL(9,6)) AS latitude,
       CAST(AVG(g.geolocation_lng) AS DECIMAL(9,6)) AS longitude, m.city, m.state
FROM g JOIN m ON m.zip_prefix = g.zip_prefix AND m.rn = 1
GROUP BY g.zip_prefix, m.city, m.state;
GO
