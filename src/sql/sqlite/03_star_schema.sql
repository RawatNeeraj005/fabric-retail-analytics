-- =============================================================================
-- 03_star_schema.sql   (SQLite - executed by tests/validate.py)
-- Star schema with stable surrogate keys and idempotent incremental upserts.
--   - Dimensions: INTEGER PRIMARY KEY surrogate (assigned once; ON CONFLICT on
--     the natural key updates attributes but never changes the surrogate).
--   - Facts: ON CONFLICT (natural key) DO UPDATE ... WHERE something changed,
--     so a re-run with no source change writes zero rows.
-- The Fabric Warehouse version uses MERGE (src/sql/warehouse/02_star_schema.sql).
-- =============================================================================

-- ---------------------------------------------------------------- config ---
-- ASSUMPTION: Olist publishes no product cost. Gross profit uses an assumed
-- cost-of-goods ratio per category (share of item price). Illustrative values,
-- to be replaced by finance. '__default__' applies to unlisted categories.
CREATE TABLE IF NOT EXISTS cfg_category_cost_ratio (
    category_en  TEXT PRIMARY KEY,
    cost_ratio   REAL NOT NULL CHECK (cost_ratio BETWEEN 0 AND 1),
    note         TEXT
);
INSERT OR IGNORE INTO cfg_category_cost_ratio VALUES
 ('__default__',            0.60, 'ILLUSTRATIVE default COGS ratio'),
 ('computers_accessories',  0.72, 'ILLUSTRATIVE - low-margin electronics'),
 ('electronics',            0.75, 'ILLUSTRATIVE'),
 ('telephony',              0.70, 'ILLUSTRATIVE'),
 ('health_beauty',          0.50, 'ILLUSTRATIVE'),
 ('perfumery',              0.48, 'ILLUSTRATIVE'),
 ('watches_gifts',          0.55, 'ILLUSTRATIVE'),
 ('bed_bath_table',         0.58, 'ILLUSTRATIVE');

-- ------------------------------------------------------------- dim_date ---
CREATE TABLE IF NOT EXISTS dim_date (
    date_key        INTEGER PRIMARY KEY,          -- yyyymmdd
    calendar_date   TEXT NOT NULL UNIQUE,
    calendar_year   INTEGER NOT NULL,
    calendar_quarter INTEGER NOT NULL,
    month_number    INTEGER NOT NULL,
    year_month      TEXT NOT NULL,
    day_of_week_iso INTEGER NOT NULL,             -- 1 = Monday
    is_weekend      INTEGER NOT NULL
);
WITH RECURSIVE d(dt) AS (
    SELECT '2016-01-01'
    UNION ALL
    SELECT DATE(dt, '+1 day') FROM d WHERE dt < '2019-12-31'
)
INSERT OR IGNORE INTO dim_date
SELECT CAST(strftime('%Y%m%d', dt) AS INTEGER), dt,
       CAST(strftime('%Y', dt) AS INTEGER),
       (CAST(strftime('%m', dt) AS INTEGER) + 2) / 3,
       CAST(strftime('%m', dt) AS INTEGER),
       strftime('%Y-%m', dt),
       ((CAST(strftime('%w', dt) AS INTEGER) + 6) % 7) + 1,
       CASE WHEN strftime('%w', dt) IN ('0', '6') THEN 1 ELSE 0 END
FROM d;

-- --------------------------------------------------------- dim_customer ---
-- Grain: customer_unique_id (the person). Attributes from the latest order.
CREATE TABLE IF NOT EXISTS dim_customer (
    customer_key        INTEGER PRIMARY KEY,
    customer_unique_id  TEXT NOT NULL UNIQUE,
    zip_prefix          TEXT,
    city                TEXT,
    state               TEXT,
    region              TEXT,
    first_order_date    TEXT,
    cohort_month        TEXT
);
INSERT INTO dim_customer (customer_unique_id, zip_prefix, city, state, region, first_order_date, cohort_month)
SELECT customer_unique_id, zip_prefix, city, state,
       CASE WHEN state IN ('SP','RJ','MG','ES') THEN 'Southeast'
            WHEN state IN ('PR','SC','RS') THEN 'South'
            WHEN state IN ('BA','PE','CE','MA','PB','RN','AL','SE','PI') THEN 'Northeast'
            WHEN state IN ('DF','GO','MT','MS') THEN 'Center-West'
            WHEN state IN ('AM','PA','RO','RR','AP','AC','TO') THEN 'North'
            ELSE 'Unknown' END,
       first_order_date, SUBSTR(first_order_date, 1, 7)
FROM (
    SELECT c.customer_unique_id, c.zip_prefix, c.city, c.state,
           MIN(CASE WHEN o.is_valid_sale = 1 THEN o.purchase_date END)
               OVER (PARTITION BY c.customer_unique_id)                       AS first_order_date,
           ROW_NUMBER() OVER (PARTITION BY c.customer_unique_id ORDER BY o.purchase_ts DESC) AS rn
    FROM stg_customers c
    JOIN stg_orders o ON o.customer_id = c.customer_id
)
WHERE rn = 1
ON CONFLICT (customer_unique_id) DO UPDATE SET
    zip_prefix = excluded.zip_prefix, city = excluded.city, state = excluded.state,
    region = excluded.region, first_order_date = excluded.first_order_date, cohort_month = excluded.cohort_month
WHERE dim_customer.zip_prefix IS NOT excluded.zip_prefix OR dim_customer.city IS NOT excluded.city
   OR dim_customer.state IS NOT excluded.state OR dim_customer.first_order_date IS NOT excluded.first_order_date;

-- ---------------------------------------------------------- dim_product ---
CREATE TABLE IF NOT EXISTS dim_product (
    product_key     INTEGER PRIMARY KEY,
    product_id      TEXT NOT NULL UNIQUE,
    category_pt     TEXT NOT NULL,
    category_en     TEXT NOT NULL,
    weight_g        INTEGER,
    volume_cm3      INTEGER,
    photos_qty      INTEGER
);
INSERT INTO dim_product (product_id, category_pt, category_en, weight_g, volume_cm3, photos_qty)
SELECT product_id, category_pt, category_en, product_weight_g,
       product_length_cm * product_height_cm * product_width_cm, product_photos_qty
FROM stg_products WHERE 1 = 1
ON CONFLICT (product_id) DO UPDATE SET
    category_pt = excluded.category_pt, category_en = excluded.category_en, weight_g = excluded.weight_g,
    volume_cm3 = excluded.volume_cm3, photos_qty = excluded.photos_qty
WHERE dim_product.category_en IS NOT excluded.category_en OR dim_product.weight_g IS NOT excluded.weight_g
   OR dim_product.volume_cm3 IS NOT excluded.volume_cm3 OR dim_product.photos_qty IS NOT excluded.photos_qty;

-- ----------------------------------------------------------- dim_seller ---
CREATE TABLE IF NOT EXISTS dim_seller (
    seller_key   INTEGER PRIMARY KEY,
    seller_id    TEXT NOT NULL UNIQUE,
    zip_prefix   TEXT,
    city         TEXT,
    state        TEXT,
    latitude     REAL,
    longitude    REAL
);
INSERT INTO dim_seller (seller_id, zip_prefix, city, state, latitude, longitude)
SELECT s.seller_id, s.zip_prefix, s.city, s.state, g.latitude, g.longitude
FROM stg_sellers s LEFT JOIN stg_geolocation g ON g.zip_prefix = s.zip_prefix
WHERE 1 = 1
ON CONFLICT (seller_id) DO UPDATE SET
    zip_prefix = excluded.zip_prefix, city = excluded.city, state = excluded.state,
    latitude = excluded.latitude, longitude = excluded.longitude
WHERE dim_seller.zip_prefix IS NOT excluded.zip_prefix OR dim_seller.city IS NOT excluded.city
   OR dim_seller.latitude IS NOT excluded.latitude;

-- ---------------------------------------------------- fact_order_item ---
-- Grain: one row per order item (order_id, order_item_id). Quarantined items excluded.
CREATE TABLE IF NOT EXISTS fact_order_item (
    order_id          TEXT NOT NULL,
    order_item_id     INTEGER NOT NULL,
    purchase_date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
    customer_key      INTEGER NOT NULL REFERENCES dim_customer(customer_key),
    product_key       INTEGER NOT NULL REFERENCES dim_product(product_key),
    seller_key        INTEGER NOT NULL REFERENCES dim_seller(seller_key),
    order_status      TEXT NOT NULL,
    is_valid_sale     INTEGER NOT NULL,
    price             REAL NOT NULL,
    freight_value     REAL NOT NULL,
    est_cogs          REAL NOT NULL,
    gross_profit      REAL NOT NULL,
    PRIMARY KEY (order_id, order_item_id)
);
INSERT INTO fact_order_item
SELECT i.order_id, i.order_item_id,
       CAST(strftime('%Y%m%d', o.purchase_date) AS INTEGER),
       dc.customer_key, dp.product_key, ds.seller_key,
       o.order_status, o.is_valid_sale,
       i.price, i.freight_value,
       ROUND(i.price * COALESCE(cr.cost_ratio, crd.cost_ratio), 2),
       ROUND(i.price - ROUND(i.price * COALESCE(cr.cost_ratio, crd.cost_ratio), 2), 2)
FROM stg_order_items i
JOIN stg_orders o      ON o.order_id = i.order_id
JOIN stg_customers c   ON c.customer_id = o.customer_id
JOIN dim_customer dc   ON dc.customer_unique_id = c.customer_unique_id
JOIN dim_product dp    ON dp.product_id = i.product_id
JOIN dim_seller ds     ON ds.seller_id = i.seller_id
LEFT JOIN cfg_category_cost_ratio cr  ON cr.category_en = dp.category_en
CROSS JOIN (SELECT cost_ratio FROM cfg_category_cost_ratio WHERE category_en = '__default__') crd
WHERE i.dq_orphan = 0 AND i.dq_non_positive_price = 0
ON CONFLICT (order_id, order_item_id) DO UPDATE SET
    order_status = excluded.order_status, is_valid_sale = excluded.is_valid_sale,
    price = excluded.price, freight_value = excluded.freight_value,
    est_cogs = excluded.est_cogs, gross_profit = excluded.gross_profit,
    customer_key = excluded.customer_key, product_key = excluded.product_key, seller_key = excluded.seller_key
WHERE fact_order_item.order_status IS NOT excluded.order_status
   OR fact_order_item.price IS NOT excluded.price
   OR fact_order_item.freight_value IS NOT excluded.freight_value
   OR fact_order_item.est_cogs IS NOT excluded.est_cogs;

-- --------------------------------------------------------- fact_order ---
-- Grain: one row per order (all statuses). Delivery and payment attributes.
CREATE TABLE IF NOT EXISTS fact_order (
    order_id                TEXT PRIMARY KEY,
    purchase_date_key       INTEGER NOT NULL REFERENCES dim_date(date_key),
    customer_key            INTEGER NOT NULL REFERENCES dim_customer(customer_key),
    order_status            TEXT NOT NULL,
    is_valid_sale           INTEGER NOT NULL,
    customer_order_number   INTEGER,              -- nth valid order of the person (NULL if not valid)
    item_count              INTEGER NOT NULL,
    items_revenue           REAL NOT NULL,
    freight_value           REAL NOT NULL,
    gross_profit            REAL NOT NULL,
    payment_value           REAL,
    primary_payment_type    TEXT,
    max_installments        INTEGER,
    estimated_delivery_date TEXT,
    delivered_date          TEXT,
    delivery_days           REAL,                 -- purchase -> delivered to customer
    days_vs_estimate        INTEGER,              -- delivered - estimated (negative = early)
    is_on_time              INTEGER,              -- NULL when not measurable
    is_delivery_measurable  INTEGER NOT NULL,
    dq_payment_mismatch     INTEGER NOT NULL,
    review_score            REAL
);
INSERT INTO fact_order
SELECT o.order_id,
       CAST(strftime('%Y%m%d', o.purchase_date) AS INTEGER),
       dc.customer_key,
       o.order_status,
       o.is_valid_sale,
       CASE WHEN o.is_valid_sale = 1 THEN
            ROW_NUMBER() OVER (PARTITION BY dc.customer_key, o.is_valid_sale ORDER BY o.purchase_ts, o.order_id)
       END,
       COALESCE(it.item_count, 0),
       ROUND(COALESCE(it.items_revenue, 0), 2),
       ROUND(COALESCE(it.freight, 0), 2),
       ROUND(COALESCE(it.gross_profit, 0), 2),
       ROUND(pay.paid, 2),
       pay.primary_type,
       pay.max_inst,
       o.estimated_delivery_date,
       DATE(o.delivered_customer_ts),
       CASE WHEN o.delivered_customer_ts IS NOT NULL
            THEN ROUND(julianday(o.delivered_customer_ts) - julianday(o.purchase_ts), 2) END,
       CASE WHEN o.delivered_customer_ts IS NOT NULL
            THEN CAST(julianday(DATE(o.delivered_customer_ts)) - julianday(o.estimated_delivery_date) AS INTEGER) END,
       CASE WHEN o.order_status = 'delivered' AND o.delivered_customer_ts IS NOT NULL
            THEN CASE WHEN DATE(o.delivered_customer_ts) <= o.estimated_delivery_date THEN 1 ELSE 0 END END,
       CASE WHEN o.order_status = 'delivered' AND o.delivered_customer_ts IS NOT NULL THEN 1 ELSE 0 END,
       CASE WHEN q.record_key IS NOT NULL THEN 1 ELSE 0 END,
       rv.review_score
FROM stg_orders o
JOIN stg_customers c ON c.customer_id = o.customer_id
JOIN dim_customer dc ON dc.customer_unique_id = c.customer_unique_id
LEFT JOIN (SELECT order_id, COUNT(*) AS item_count, SUM(price) AS items_revenue,
                  SUM(freight_value) AS freight, SUM(gross_profit) AS gross_profit
           FROM fact_order_item GROUP BY order_id) it ON it.order_id = o.order_id
LEFT JOIN (SELECT order_id, SUM(payment_value) AS paid, MAX(payment_installments) AS max_inst,
                  (SELECT p2.payment_type FROM stg_order_payments p2 WHERE p2.order_id = p.order_id
                   ORDER BY p2.payment_value DESC, p2.payment_sequential LIMIT 1) AS primary_type
           FROM stg_order_payments p GROUP BY order_id) pay ON pay.order_id = o.order_id
LEFT JOIN (SELECT order_id, AVG(review_score) AS review_score FROM stg_order_reviews GROUP BY order_id) rv
       ON rv.order_id = o.order_id
LEFT JOIN dq_quarantine q ON q.rule_id = 'PAYMENT_MISMATCH' AND q.record_key = o.order_id
WHERE 1 = 1
ON CONFLICT (order_id) DO UPDATE SET
    order_status = excluded.order_status, is_valid_sale = excluded.is_valid_sale,
    customer_order_number = excluded.customer_order_number, item_count = excluded.item_count,
    items_revenue = excluded.items_revenue, freight_value = excluded.freight_value,
    gross_profit = excluded.gross_profit, payment_value = excluded.payment_value,
    primary_payment_type = excluded.primary_payment_type, max_installments = excluded.max_installments,
    delivered_date = excluded.delivered_date, delivery_days = excluded.delivery_days,
    days_vs_estimate = excluded.days_vs_estimate, is_on_time = excluded.is_on_time,
    is_delivery_measurable = excluded.is_delivery_measurable,
    dq_payment_mismatch = excluded.dq_payment_mismatch, review_score = excluded.review_score
WHERE fact_order.order_status IS NOT excluded.order_status
   OR fact_order.customer_order_number IS NOT excluded.customer_order_number
   OR fact_order.items_revenue IS NOT excluded.items_revenue
   OR fact_order.gross_profit IS NOT excluded.gross_profit
   OR fact_order.payment_value IS NOT excluded.payment_value
   OR fact_order.delivered_date IS NOT excluded.delivered_date
   OR fact_order.review_score IS NOT excluded.review_score
   OR fact_order.dq_payment_mismatch IS NOT excluded.dq_payment_mismatch;

-- ------------------------------------------------------- fact_payment ---
CREATE TABLE IF NOT EXISTS fact_payment (
    order_id             TEXT NOT NULL,
    payment_sequential   INTEGER NOT NULL,
    purchase_date_key    INTEGER NOT NULL,
    customer_key         INTEGER NOT NULL,
    payment_type         TEXT NOT NULL,
    payment_installments INTEGER NOT NULL,
    payment_value        REAL NOT NULL,
    PRIMARY KEY (order_id, payment_sequential)
);
INSERT INTO fact_payment
SELECT p.order_id, p.payment_sequential, f.purchase_date_key, f.customer_key,
       p.payment_type, p.payment_installments, p.payment_value
FROM stg_order_payments p
JOIN fact_order f ON f.order_id = p.order_id
WHERE 1 = 1
ON CONFLICT (order_id, payment_sequential) DO UPDATE SET
    payment_type = excluded.payment_type, payment_installments = excluded.payment_installments,
    payment_value = excluded.payment_value
WHERE fact_payment.payment_value IS NOT excluded.payment_value
   OR fact_payment.payment_type IS NOT excluded.payment_type
   OR fact_payment.payment_installments IS NOT excluded.payment_installments;

CREATE INDEX IF NOT EXISTS ix_foi_product ON fact_order_item (product_key);
CREATE INDEX IF NOT EXISTS ix_foi_customer ON fact_order_item (customer_key);
CREATE INDEX IF NOT EXISTS ix_fo_customer ON fact_order (customer_key);
