/* =============================================================================
   03_kpi_views.sql - Fabric Warehouse wh_retail (T-SQL)
   KPI views. Same formulas as src/sql/sqlite/04_kpi_views.sql (executed by
   tests/validate.py); this file adapts syntax to T-SQL.
   STATUS: reference T-SQL, not executed.
   ============================================================================= */

CREATE OR ALTER VIEW rpt.vw_kpi_monthly AS
SELECT d.year_month,
       COUNT(*)                                                        AS orders,
       COUNT(DISTINCT f.customer_key)                                  AS customers,
       SUM(f.items_revenue)                                            AS revenue,
       SUM(f.items_revenue + f.freight_value)                          AS gmv,
       SUM(f.gross_profit)                                             AS gross_profit,
       CAST(SUM(f.gross_profit) / NULLIF(SUM(f.items_revenue), 0) AS DECIMAL(9,4)) AS gross_margin_pct,
       CAST(SUM(f.items_revenue) / NULLIF(COUNT(*), 0) AS DECIMAL(12,2)) AS aov,
       SUM(CASE WHEN f.customer_order_number = 1 THEN 1 ELSE 0 END)   AS first_orders,
       SUM(CASE WHEN f.customer_order_number > 1 THEN 1 ELSE 0 END)   AS repeat_orders
FROM dw.fact_order f
JOIN dw.dim_date d ON d.date_key = f.purchase_date_key
WHERE f.is_valid_sale = 1
GROUP BY d.year_month;
GO

CREATE OR ALTER VIEW rpt.vw_cohort_retention AS
WITH activity AS (
    SELECT DISTINCT dc.customer_key, dc.cohort_month, d.year_month AS active_month
    FROM dw.fact_order f
    JOIN dw.dim_customer dc ON dc.customer_key = f.customer_key
    JOIN dw.dim_date d      ON d.date_key = f.purchase_date_key
    WHERE f.is_valid_sale = 1
), sized AS (
    SELECT cohort_month, COUNT(DISTINCT customer_key) AS cohort_size FROM activity GROUP BY cohort_month
)
SELECT a.cohort_month,
       DATEDIFF(MONTH, CAST(a.cohort_month + '-01' AS DATE), CAST(a.active_month + '-01' AS DATE)) AS months_since_first,
       s.cohort_size,
       COUNT(DISTINCT a.customer_key)                                   AS active_customers,
       CAST(1.0 * COUNT(DISTINCT a.customer_key) / s.cohort_size AS DECIMAL(9,4)) AS retention_pct
FROM activity a JOIN sized s ON s.cohort_month = a.cohort_month
GROUP BY a.cohort_month, a.active_month, s.cohort_size;
GO

CREATE OR ALTER VIEW rpt.vw_delivery_performance AS
SELECT d.year_month, dc.state AS customer_state,
       COUNT(*)                                                         AS delivered_orders,
       SUM(CAST(f.is_on_time AS INT))                                   AS on_time_orders,
       CAST(1.0 * SUM(CAST(f.is_on_time AS INT)) / COUNT(*) AS DECIMAL(9,4)) AS on_time_pct,
       CAST(AVG(f.delivery_days) AS DECIMAL(9,2))                       AS avg_delivery_days,
       CAST(AVG(CASE WHEN f.is_on_time = 0 THEN 1.0 * f.days_vs_estimate END) AS DECIMAL(9,2)) AS avg_days_late_when_late,
       CAST(AVG(f.review_score) AS DECIMAL(3,2))                        AS avg_review_score
FROM dw.fact_order f
JOIN dw.dim_date d      ON d.date_key = f.purchase_date_key
JOIN dw.dim_customer dc ON dc.customer_key = f.customer_key
WHERE f.is_delivery_measurable = 1
GROUP BY d.year_month, dc.state;
GO

CREATE OR ALTER VIEW rpt.vw_top_products AS
WITH p AS (
    SELECT i.product_key, dp.product_id, dp.category_en, COUNT(*) AS units,
           COUNT(DISTINCT i.order_id) AS orders, SUM(i.price) AS revenue, SUM(i.gross_profit) AS gross_profit
    FROM dw.fact_order_item i JOIN dw.dim_product dp ON dp.product_key = i.product_key
    WHERE i.is_valid_sale = 1
    GROUP BY i.product_key, dp.product_id, dp.category_en
)
SELECT p.*,
       DENSE_RANK() OVER (ORDER BY revenue DESC)                          AS revenue_rank,
       DENSE_RANK() OVER (PARTITION BY category_en ORDER BY revenue DESC) AS rank_in_category,
       CAST(revenue / SUM(revenue) OVER () AS DECIMAL(9,4))               AS revenue_share
FROM p;
GO

CREATE OR ALTER VIEW rpt.vw_customer_rfm AS
WITH snap AS (
    SELECT DATEADD(DAY, 1, MAX(d.calendar_date)) AS snapshot_date
    FROM dw.fact_order f JOIN dw.dim_date d ON d.date_key = f.purchase_date_key
), base AS (
    SELECT f.customer_key,
           DATEDIFF(DAY, MAX(d.calendar_date), (SELECT snapshot_date FROM snap)) AS recency_days,
           COUNT(*) AS frequency, SUM(f.items_revenue) AS monetary
    FROM dw.fact_order f JOIN dw.dim_date d ON d.date_key = f.purchase_date_key
    WHERE f.is_valid_sale = 1
    GROUP BY f.customer_key
), scored AS (
    SELECT b.*,
           NTILE(5) OVER (ORDER BY recency_days DESC, customer_key) AS r_score,
           CASE WHEN frequency >= 3 THEN 5 WHEN frequency = 2 THEN 3 ELSE 1 END AS f_score,
           NTILE(5) OVER (ORDER BY monetary, customer_key) AS m_score
    FROM base b
)
SELECT s.*,
       CONCAT(s.r_score, s.f_score, s.m_score) AS rfm_code,
       CASE WHEN s.r_score >= 4 AND s.f_score >= 3 AND s.m_score >= 4 THEN 'Champions'
            WHEN s.f_score >= 3 AND s.r_score >= 3 THEN 'Loyal'
            WHEN s.f_score >= 3 THEN 'At Risk Loyal'
            WHEN s.r_score >= 4 AND s.m_score >= 4 THEN 'New High Value'
            WHEN s.r_score >= 4 THEN 'New'
            WHEN s.r_score = 3 THEN 'Needs Attention'
            WHEN s.m_score >= 4 THEN 'Cannot Lose (high spend, lapsed)'
            ELSE 'Hibernating' END AS rfm_segment
FROM scored s;
GO

/* ---------------------------------------------------------------------------
   Materialised serving tables for the Direct Lake model (Direct Lake cannot
   read views without falling back to DirectQuery).
   --------------------------------------------------------------------------- */
IF OBJECT_ID('dw.dim_month_offset') IS NULL
BEGIN
    CREATE TABLE dw.dim_month_offset (month_offset SMALLINT NOT NULL);
    INSERT INTO dw.dim_month_offset (month_offset)
    SELECT value FROM GENERATE_SERIES(0, 24);
END;
GO

IF OBJECT_ID('dw.security_user_region') IS NULL
CREATE TABLE dw.security_user_region (user_principal_name VARCHAR(256) NOT NULL, region VARCHAR(20) NOT NULL);
GO

IF OBJECT_ID('dw.customer_value') IS NULL
CREATE TABLE dw.customer_value (
    customer_key INT NOT NULL, recency_days INT NOT NULL, frequency INT NOT NULL, monetary DECIMAL(14,2) NOT NULL,
    r_score SMALLINT NOT NULL, f_score SMALLINT NOT NULL, m_score SMALLINT NOT NULL, rfm_code CHAR(3) NOT NULL,
    rfm_segment VARCHAR(40) NOT NULL, historical_clv_gp DECIMAL(14,2) NULL, predicted_clv_24m_gp DECIMAL(14,2) NULL,
    refreshed_at DATETIME2(6) NOT NULL);
GO

-- Predicted CLV heuristic: see src/sql/sqlite/04_kpi_views.sql (vw_customer_clv), executed by tests.
CREATE OR ALTER PROCEDURE etl.usp_refresh_customer_value AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
        DELETE FROM dw.customer_value;
        WITH c AS (
            SELECT f.customer_key, COUNT(*) AS orders, SUM(f.items_revenue) AS revenue, SUM(f.gross_profit) AS gp,
                   MIN(d.calendar_date) AS first_d, MAX(d.calendar_date) AS last_d
            FROM dw.fact_order f JOIN dw.dim_date d ON d.date_key = f.purchase_date_key
            WHERE f.is_valid_sale = 1 GROUP BY f.customer_key
        ), pop AS (
            SELECT AVG(CASE WHEN orders > 1 THEN 1.0 ELSE 0.0 END) AS repeat_probability FROM c
        ), clv AS (
            SELECT c.customer_key, c.gp AS historical_clv_gp,
                   c.gp + (c.revenue / c.orders) * (c.gp / NULLIF(c.revenue, 0)) *
                       CASE WHEN c.orders > 1
                            THEN IIF((c.orders - 1) * 24.0 / IIF(DATEDIFF(DAY, c.first_d, c.last_d) / 30.4 < 1, 1,
                                     DATEDIFF(DAY, c.first_d, c.last_d) / 30.4) > 6, 6,
                                     (c.orders - 1) * 24.0 / IIF(DATEDIFF(DAY, c.first_d, c.last_d) / 30.4 < 1, 1,
                                     DATEDIFF(DAY, c.first_d, c.last_d) / 30.4))
                            ELSE (SELECT repeat_probability FROM pop) END AS predicted_clv_24m_gp
            FROM c
        )
        INSERT INTO dw.customer_value
        SELECT r.customer_key, r.recency_days, r.frequency, r.monetary, r.r_score, r.f_score, r.m_score,
               r.rfm_code, r.rfm_segment, clv.historical_clv_gp, clv.predicted_clv_24m_gp, SYSUTCDATETIME()
        FROM rpt.vw_customer_rfm r JOIN clv ON clv.customer_key = r.customer_key;
    COMMIT TRANSACTION;
END;
GO
