-- =============================================================================
-- 01_staging.sql   (SQLite - executed by tests/validate.py)
-- Staging layer: one view per source table. Cleans, types and de-duplicates
-- without changing grain (except geolocation, which is collapsed to one row per
-- zip prefix, and reviews, which are de-duplicated). Mirrors the Fabric silver
-- layer; the T-SQL version is src/sql/warehouse/01_staging.sql.
-- Source timestamps are TEXT 'YYYY-MM-DD HH:MM:SS' (Brazil local time, no TZ).
-- =============================================================================

DROP VIEW IF EXISTS stg_orders;
CREATE VIEW stg_orders AS
SELECT
    o.order_id,
    o.customer_id,
    LOWER(TRIM(o.order_status))                                   AS order_status,
    o.order_purchase_timestamp                                    AS purchase_ts,
    DATE(o.order_purchase_timestamp)                              AS purchase_date,
    o.order_approved_at                                           AS approved_ts,
    o.order_delivered_carrier_date                                AS delivered_carrier_ts,
    o.order_delivered_customer_date                               AS delivered_customer_ts,
    DATE(o.order_estimated_delivery_date)                         AS estimated_delivery_date,
    CASE WHEN LOWER(o.order_status) IN ('canceled', 'unavailable') THEN 0 ELSE 1 END AS is_valid_sale,
    CASE WHEN LOWER(o.order_status) = 'delivered' AND o.order_delivered_customer_date IS NULL
         THEN 1 ELSE 0 END                                        AS dq_delivered_without_date
FROM orders o;

DROP VIEW IF EXISTS stg_customers;
CREATE VIEW stg_customers AS
SELECT
    customer_id,                                   -- one per ORDER in Olist
    customer_unique_id,                            -- the person; grain of dim_customer
    printf('%05d', CAST(customer_zip_code_prefix AS INTEGER)) AS zip_prefix,
    LOWER(TRIM(customer_city))                     AS city,
    UPPER(TRIM(customer_state))                    AS state
FROM customers;

DROP VIEW IF EXISTS stg_order_items;
CREATE VIEW stg_order_items AS
SELECT
    i.order_id,
    CAST(i.order_item_id AS INTEGER)               AS order_item_id,
    i.product_id,
    i.seller_id,
    i.shipping_limit_date                          AS shipping_limit_ts,
    ROUND(CAST(i.price AS REAL), 2)                AS price,
    ROUND(CAST(i.freight_value AS REAL), 2)        AS freight_value,
    CASE WHEN o.order_id IS NULL THEN 1 ELSE 0 END AS dq_orphan,
    CASE WHEN CAST(i.price AS REAL) <= 0 THEN 1 ELSE 0 END AS dq_non_positive_price
FROM order_items i
LEFT JOIN orders o ON o.order_id = i.order_id;

DROP VIEW IF EXISTS stg_order_payments;
CREATE VIEW stg_order_payments AS
SELECT
    order_id,
    CAST(payment_sequential AS INTEGER)            AS payment_sequential,
    LOWER(TRIM(payment_type))                      AS payment_type,
    CAST(payment_installments AS INTEGER)          AS payment_installments,
    ROUND(CAST(payment_value AS REAL), 2)          AS payment_value
FROM order_payments;

-- The source contains exact duplicate review rows; keep one per (review_id, order_id).
DROP VIEW IF EXISTS stg_order_reviews;
CREATE VIEW stg_order_reviews AS
SELECT review_id, order_id, review_score, review_creation_date, review_answer_timestamp
FROM (
    SELECT r.*,
           ROW_NUMBER() OVER (PARTITION BY r.review_id, r.order_id
                              ORDER BY r.review_answer_timestamp DESC) AS rn
    FROM order_reviews r
)
WHERE rn = 1;

DROP VIEW IF EXISTS stg_products;
CREATE VIEW stg_products AS
SELECT
    p.product_id,
    COALESCE(p.product_category_name, 'unknown')                        AS category_pt,
    COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS category_en,
    CASE WHEN p.product_category_name IS NULL THEN 1 ELSE 0 END          AS dq_null_category,
    CASE WHEN p.product_category_name IS NOT NULL
          AND t.product_category_name IS NULL THEN 1 ELSE 0 END          AS dq_missing_translation,
    p.product_name_lenght                                                AS product_name_length,   -- source spelling
    p.product_description_lenght                                         AS product_description_length,
    p.product_photos_qty,
    p.product_weight_g,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm
FROM products p
LEFT JOIN product_category_name_translation t
       ON t.product_category_name = p.product_category_name;

DROP VIEW IF EXISTS stg_sellers;
CREATE VIEW stg_sellers AS
SELECT
    seller_id,
    printf('%05d', CAST(seller_zip_code_prefix AS INTEGER)) AS zip_prefix,
    LOWER(TRIM(seller_city))                       AS city,
    UPPER(TRIM(seller_state))                      AS state
FROM sellers;

-- Many rows per zip prefix in the source: average the coordinates, take the
-- most frequent city/state (ties broken alphabetically).
DROP VIEW IF EXISTS stg_geolocation;
CREATE VIEW stg_geolocation AS
WITH g AS (
    SELECT printf('%05d', CAST(geolocation_zip_code_prefix AS INTEGER)) AS zip_prefix,
           geolocation_lat, geolocation_lng,
           LOWER(TRIM(geolocation_city)) AS city, UPPER(TRIM(geolocation_state)) AS state
    FROM geolocation
),
mode_city AS (
    SELECT zip_prefix, city, state,
           ROW_NUMBER() OVER (PARTITION BY zip_prefix ORDER BY COUNT(*) DESC, city, state) AS rn
    FROM g GROUP BY zip_prefix, city, state
)
SELECT g.zip_prefix,
       ROUND(AVG(g.geolocation_lat), 6) AS latitude,
       ROUND(AVG(g.geolocation_lng), 6) AS longitude,
       m.city, m.state
FROM g
JOIN mode_city m ON m.zip_prefix = g.zip_prefix AND m.rn = 1
GROUP BY g.zip_prefix, m.city, m.state;
