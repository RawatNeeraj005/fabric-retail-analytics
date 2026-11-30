/* =============================================================================
   02_star_schema.sql - Fabric Warehouse wh_retail (T-SQL)
   Star schema tables + incremental, idempotent load procedures.
   - Dimension surrogate keys: MAX(key) + ROW_NUMBER() for new natural keys only
     (stable across reloads; Fabric Warehouse IDENTITY not relied on).
   - Facts: MERGE on the natural key, UPDATE only when a tracked column changed.
     If MERGE is not available in your Fabric Warehouse release, replace each
     MERGE with DELETE-changed-keys + INSERT in one transaction (pattern in the
     transportation repo, etl.usp_load_fact_trip).
   Logic equals src/sql/sqlite/03_star_schema.sql, which IS executed by tests.
   STATUS: reference T-SQL, not executed.
   ============================================================================= */

IF OBJECT_ID('etl.cfg_category_cost_ratio') IS NULL
BEGIN
    CREATE TABLE etl.cfg_category_cost_ratio (
        category_en VARCHAR(100) NOT NULL, cost_ratio DECIMAL(5,4) NOT NULL, note VARCHAR(200) NULL);
    -- ILLUSTRATIVE assumptions: Olist has no product cost data
    INSERT INTO etl.cfg_category_cost_ratio VALUES
     ('__default__', 0.60, 'ILLUSTRATIVE default'), ('computers_accessories', 0.72, 'ILLUSTRATIVE'),
     ('electronics', 0.75, 'ILLUSTRATIVE'), ('telephony', 0.70, 'ILLUSTRATIVE'),
     ('health_beauty', 0.50, 'ILLUSTRATIVE'), ('perfumery', 0.48, 'ILLUSTRATIVE'),
     ('watches_gifts', 0.55, 'ILLUSTRATIVE'), ('bed_bath_table', 0.58, 'ILLUSTRATIVE');
END;
GO

IF OBJECT_ID('dw.dim_customer') IS NULL
CREATE TABLE dw.dim_customer (
    customer_key INT NOT NULL, customer_unique_id VARCHAR(32) NOT NULL, zip_prefix CHAR(5) NULL,
    city VARCHAR(100) NULL, state CHAR(2) NULL, region VARCHAR(20) NULL,
    first_order_date DATE NULL, cohort_month CHAR(7) NULL, updated_at DATETIME2(6) NOT NULL);
IF OBJECT_ID('dw.dim_product') IS NULL
CREATE TABLE dw.dim_product (
    product_key INT NOT NULL, product_id VARCHAR(32) NOT NULL, category_pt VARCHAR(100) NOT NULL,
    category_en VARCHAR(100) NOT NULL, weight_g INT NULL, volume_cm3 INT NULL, photos_qty INT NULL);
IF OBJECT_ID('dw.dim_seller') IS NULL
CREATE TABLE dw.dim_seller (
    seller_key INT NOT NULL, seller_id VARCHAR(32) NOT NULL, zip_prefix CHAR(5) NULL, city VARCHAR(100) NULL,
    state CHAR(2) NULL, latitude DECIMAL(9,6) NULL, longitude DECIMAL(9,6) NULL);
IF OBJECT_ID('dw.dim_date') IS NULL
CREATE TABLE dw.dim_date (
    date_key INT NOT NULL, calendar_date DATE NOT NULL, calendar_year SMALLINT NOT NULL,
    calendar_quarter SMALLINT NOT NULL, month_number SMALLINT NOT NULL, year_month CHAR(7) NOT NULL,
    day_of_week_iso SMALLINT NOT NULL, is_weekend BIT NOT NULL);
IF OBJECT_ID('dw.fact_order_item') IS NULL
CREATE TABLE dw.fact_order_item (
    order_id VARCHAR(32) NOT NULL, order_item_id INT NOT NULL, purchase_date_key INT NOT NULL,
    customer_key INT NOT NULL, product_key INT NOT NULL, seller_key INT NOT NULL,
    order_status VARCHAR(20) NOT NULL, is_valid_sale BIT NOT NULL,
    price DECIMAL(12,2) NOT NULL, freight_value DECIMAL(12,2) NOT NULL,
    est_cogs DECIMAL(12,2) NOT NULL, gross_profit DECIMAL(12,2) NOT NULL, updated_at DATETIME2(6) NOT NULL);
IF OBJECT_ID('dw.fact_order') IS NULL
CREATE TABLE dw.fact_order (
    order_id VARCHAR(32) NOT NULL, purchase_date_key INT NOT NULL, customer_key INT NOT NULL,
    order_status VARCHAR(20) NOT NULL, is_valid_sale BIT NOT NULL, customer_order_number INT NULL,
    item_count INT NOT NULL, items_revenue DECIMAL(12,2) NOT NULL, freight_value DECIMAL(12,2) NOT NULL,
    gross_profit DECIMAL(12,2) NOT NULL, payment_value DECIMAL(12,2) NULL, primary_payment_type VARCHAR(20) NULL,
    max_installments INT NULL, estimated_delivery_date DATE NULL, delivered_date DATE NULL,
    delivery_days DECIMAL(9,2) NULL, days_vs_estimate INT NULL, is_on_time BIT NULL,
    is_delivery_measurable BIT NOT NULL, dq_payment_mismatch BIT NOT NULL, review_score DECIMAL(3,2) NULL,
    updated_at DATETIME2(6) NOT NULL);
IF OBJECT_ID('dw.fact_payment') IS NULL
CREATE TABLE dw.fact_payment (
    order_id VARCHAR(32) NOT NULL, payment_sequential INT NOT NULL, purchase_date_key INT NOT NULL,
    customer_key INT NOT NULL, payment_type VARCHAR(20) NOT NULL, payment_installments INT NOT NULL,
    payment_value DECIMAL(12,2) NOT NULL);
GO
IF NOT EXISTS (SELECT 1 FROM sys.key_constraints WHERE name = 'pk_fact_order_item')
    ALTER TABLE dw.fact_order_item ADD CONSTRAINT pk_fact_order_item PRIMARY KEY NONCLUSTERED (order_id, order_item_id) NOT ENFORCED;
IF NOT EXISTS (SELECT 1 FROM sys.key_constraints WHERE name = 'pk_fact_order')
    ALTER TABLE dw.fact_order ADD CONSTRAINT pk_fact_order PRIMARY KEY NONCLUSTERED (order_id) NOT ENFORCED;
GO

CREATE OR ALTER PROCEDURE etl.usp_load_dim_customer AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @max_key INT = COALESCE((SELECT MAX(customer_key) FROM dw.dim_customer), 0);

    WITH latest AS (
        SELECT c.customer_unique_id, c.zip_prefix, c.city, c.state,
               MIN(CASE WHEN o.is_valid_sale = 1 THEN o.purchase_date END)
                   OVER (PARTITION BY c.customer_unique_id) AS first_order_date,
               ROW_NUMBER() OVER (PARTITION BY c.customer_unique_id ORDER BY o.purchase_ts DESC) AS rn
        FROM stg.customers c JOIN stg.orders o ON o.customer_id = c.customer_id
    ), src AS (
        SELECT customer_unique_id, zip_prefix, city, state,
               CASE WHEN state IN ('SP','RJ','MG','ES') THEN 'Southeast' WHEN state IN ('PR','SC','RS') THEN 'South'
                    WHEN state IN ('BA','PE','CE','MA','PB','RN','AL','SE','PI') THEN 'Northeast'
                    WHEN state IN ('DF','GO','MT','MS') THEN 'Center-West'
                    WHEN state IN ('AM','PA','RO','RR','AP','AC','TO') THEN 'North' ELSE 'Unknown' END AS region,
               first_order_date, LEFT(CONVERT(VARCHAR(10), first_order_date, 23), 7) AS cohort_month
        FROM latest WHERE rn = 1
    )
    MERGE dw.dim_customer AS t
    USING (SELECT s.*, @max_key + ROW_NUMBER() OVER (ORDER BY s.customer_unique_id) AS new_key FROM src s
           WHERE NOT EXISTS (SELECT 1 FROM dw.dim_customer d WHERE d.customer_unique_id = s.customer_unique_id)
           UNION ALL
           SELECT s.*, NULL FROM src s
           WHERE EXISTS (SELECT 1 FROM dw.dim_customer d WHERE d.customer_unique_id = s.customer_unique_id)) AS s
    ON t.customer_unique_id = s.customer_unique_id
    WHEN MATCHED AND (ISNULL(t.city,'') <> ISNULL(s.city,'') OR ISNULL(t.state,'') <> ISNULL(s.state,'')
                      OR ISNULL(t.zip_prefix,'') <> ISNULL(s.zip_prefix,'')
                      OR ISNULL(t.first_order_date,'19000101') <> ISNULL(s.first_order_date,'19000101'))
        THEN UPDATE SET zip_prefix = s.zip_prefix, city = s.city, state = s.state, region = s.region,
                        first_order_date = s.first_order_date, cohort_month = s.cohort_month, updated_at = SYSUTCDATETIME()
    WHEN NOT MATCHED BY TARGET
        THEN INSERT (customer_key, customer_unique_id, zip_prefix, city, state, region, first_order_date, cohort_month, updated_at)
             VALUES (s.new_key, s.customer_unique_id, s.zip_prefix, s.city, s.state, s.region, s.first_order_date, s.cohort_month, SYSUTCDATETIME());
END;
GO

-- dim_product and dim_seller follow the same pattern (omitted for brevity; see SQLite file for column logic).

CREATE OR ALTER PROCEDURE etl.usp_load_fact_order_item AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @default_ratio DECIMAL(5,4) = (SELECT cost_ratio FROM etl.cfg_category_cost_ratio WHERE category_en = '__default__');

    MERGE dw.fact_order_item AS t
    USING (
        SELECT i.order_id, i.order_item_id,
               CAST(CONVERT(CHAR(8), o.purchase_date, 112) AS INT) AS purchase_date_key,
               dc.customer_key, dp.product_key, ds.seller_key, o.order_status, o.is_valid_sale,
               i.price, i.freight_value,
               CAST(ROUND(i.price * COALESCE(cr.cost_ratio, @default_ratio), 2) AS DECIMAL(12,2)) AS est_cogs
        FROM stg.order_items i
        JOIN stg.orders o       ON o.order_id = i.order_id
        JOIN stg.customers c    ON c.customer_id = o.customer_id
        JOIN dw.dim_customer dc ON dc.customer_unique_id = c.customer_unique_id
        JOIN dw.dim_product dp  ON dp.product_id = i.product_id
        JOIN dw.dim_seller ds   ON ds.seller_id = i.seller_id
        LEFT JOIN etl.cfg_category_cost_ratio cr ON cr.category_en = dp.category_en
        WHERE i.dq_orphan = 0 AND i.dq_non_positive_price = 0
    ) AS s
    ON t.order_id = s.order_id AND t.order_item_id = s.order_item_id
    WHEN MATCHED AND (t.order_status <> s.order_status OR t.price <> s.price
                      OR t.freight_value <> s.freight_value OR t.est_cogs <> s.est_cogs)
        THEN UPDATE SET order_status = s.order_status, is_valid_sale = s.is_valid_sale, price = s.price,
                        freight_value = s.freight_value, est_cogs = s.est_cogs, gross_profit = s.price - s.est_cogs,
                        customer_key = s.customer_key, product_key = s.product_key, seller_key = s.seller_key,
                        updated_at = SYSUTCDATETIME()
    WHEN NOT MATCHED BY TARGET
        THEN INSERT VALUES (s.order_id, s.order_item_id, s.purchase_date_key, s.customer_key, s.product_key,
                            s.seller_key, s.order_status, s.is_valid_sale, s.price, s.freight_value, s.est_cogs,
                            s.price - s.est_cogs, SYSUTCDATETIME());
END;
GO

-- etl.usp_load_fact_order: same MERGE pattern on order_id; column logic in
-- src/sql/sqlite/03_star_schema.sql (fact_order section).

CREATE OR ALTER PROCEDURE etl.usp_load_all AS
BEGIN
    EXEC etl.usp_load_dim_customer;
    -- EXEC etl.usp_load_dim_product; EXEC etl.usp_load_dim_seller;
    EXEC etl.usp_load_fact_order_item;
    -- EXEC etl.usp_load_fact_order;  EXEC etl.usp_load_fact_payment;
    EXEC etl.usp_refresh_customer_value;      -- defined in 03_kpi_views.sql
END;
GO
