-- =============================================================================
-- 04_kpi_views.sql   (SQLite - executed by tests/validate.py)
-- KPI views over the star schema. Definitions: KPIFramework.md.
-- Revenue = item price of valid sales (status not canceled/unavailable),
-- excluding freight; recognised on purchase date.
-- =============================================================================

-- Executive: monthly revenue, gross profit, orders, AOV
DROP VIEW IF EXISTS vw_kpi_monthly;
CREATE VIEW vw_kpi_monthly AS
SELECT
    d.year_month,
    COUNT(*)                                                    AS orders,
    COUNT(DISTINCT f.customer_key)                              AS customers,
    ROUND(SUM(f.items_revenue), 2)                              AS revenue,
    ROUND(SUM(f.items_revenue + f.freight_value), 2)            AS gmv,
    ROUND(SUM(f.gross_profit), 2)                               AS gross_profit,
    ROUND(SUM(f.gross_profit) / NULLIF(SUM(f.items_revenue), 0), 4) AS gross_margin_pct,
    ROUND(SUM(f.items_revenue) / NULLIF(COUNT(*), 0), 2)        AS aov,
    SUM(CASE WHEN f.customer_order_number = 1 THEN 1 ELSE 0 END) AS first_orders,
    SUM(CASE WHEN f.customer_order_number > 1 THEN 1 ELSE 0 END) AS repeat_orders
FROM fact_order f
JOIN dim_date d ON d.date_key = f.purchase_date_key
WHERE f.is_valid_sale = 1
GROUP BY d.year_month;

-- Customer lifetime value at person grain.
--   historical_clv_gp     = gross profit to date
--   predicted_clv_24m_gp  = historical GP + customer AOV x GP margin x expected future orders (24 months)
-- Expected future orders (ASSUMPTION, simple heuristic - not a fitted BG/NBD model):
--   repeat buyers : observed repeat rate (orders-1 per tenure month) x 24, capped at 6
--   one-time buyers: population repeat probability (share of buyers with > 1 order)
DROP VIEW IF EXISTS vw_customer_clv;
CREATE VIEW vw_customer_clv AS
WITH c AS (
    SELECT f.customer_key,
           COUNT(*)                         AS orders,
           SUM(f.items_revenue)             AS revenue,
           SUM(f.gross_profit)              AS gross_profit,
           MIN(d.calendar_date)             AS first_order_date,
           MAX(d.calendar_date)             AS last_order_date
    FROM fact_order f JOIN dim_date d ON d.date_key = f.purchase_date_key
    WHERE f.is_valid_sale = 1
    GROUP BY f.customer_key
),
pop AS (
    SELECT AVG(CASE WHEN orders > 1 THEN 1.0 ELSE 0.0 END) AS repeat_probability FROM c
),
e AS (
    SELECT c.*,
           (julianday(c.last_order_date) - julianday(c.first_order_date)) / 30.4 AS tenure_months,
           CASE WHEN c.orders > 1
                THEN MIN(6.0, (c.orders - 1) * 24.0
                              / MAX(1.0, (julianday(c.last_order_date) - julianday(c.first_order_date)) / 30.4))
                ELSE (SELECT repeat_probability FROM pop) END AS expected_future_orders_24m
    FROM c
)
SELECT
    e.customer_key,
    dc.state,
    dc.cohort_month,
    e.orders,
    ROUND(e.revenue, 2)                                         AS historical_revenue,
    ROUND(e.gross_profit, 2)                                    AS historical_clv_gp,
    ROUND(e.revenue / e.orders, 2)                              AS customer_aov,
    ROUND(e.tenure_months, 1)                                   AS tenure_months,
    ROUND(e.expected_future_orders_24m, 3)                      AS expected_future_orders_24m,
    ROUND(e.gross_profit + (e.revenue / e.orders) * (e.gross_profit / NULLIF(e.revenue, 0))
                         * e.expected_future_orders_24m, 2)     AS predicted_clv_24m_gp
FROM e JOIN dim_customer dc ON dc.customer_key = e.customer_key;

-- Cohort retention: share of a first-purchase cohort active N months later
DROP VIEW IF EXISTS vw_cohort_retention;
CREATE VIEW vw_cohort_retention AS
WITH activity AS (
    SELECT DISTINCT dc.customer_key, dc.cohort_month, d.year_month AS active_month
    FROM fact_order f
    JOIN dim_customer dc ON dc.customer_key = f.customer_key
    JOIN dim_date d      ON d.date_key = f.purchase_date_key
    WHERE f.is_valid_sale = 1
),
sized AS (
    SELECT cohort_month, COUNT(DISTINCT customer_key) AS cohort_size FROM activity GROUP BY cohort_month
)
SELECT
    a.cohort_month,
    (CAST(SUBSTR(a.active_month, 1, 4) AS INTEGER) - CAST(SUBSTR(a.cohort_month, 1, 4) AS INTEGER)) * 12
      + CAST(SUBSTR(a.active_month, 6, 2) AS INTEGER) - CAST(SUBSTR(a.cohort_month, 6, 2) AS INTEGER) AS months_since_first,
    s.cohort_size,
    COUNT(DISTINCT a.customer_key)                              AS active_customers,
    ROUND(1.0 * COUNT(DISTINCT a.customer_key) / s.cohort_size, 4) AS retention_pct
FROM activity a JOIN sized s ON s.cohort_month = a.cohort_month
GROUP BY a.cohort_month, months_since_first, s.cohort_size;

-- Delivery performance (delivered orders with a delivery date only)
DROP VIEW IF EXISTS vw_delivery_performance;
CREATE VIEW vw_delivery_performance AS
SELECT
    d.year_month,
    dc.state                                                    AS customer_state,
    COUNT(*)                                                    AS delivered_orders,
    SUM(f.is_on_time)                                           AS on_time_orders,
    ROUND(1.0 * SUM(f.is_on_time) / COUNT(*), 4)                AS on_time_pct,
    ROUND(AVG(f.delivery_days), 2)                              AS avg_delivery_days,
    ROUND(AVG(CASE WHEN f.is_on_time = 0 THEN f.days_vs_estimate END), 2) AS avg_days_late_when_late,
    ROUND(AVG(f.review_score), 2)                               AS avg_review_score
FROM fact_order f
JOIN dim_date d      ON d.date_key = f.purchase_date_key
JOIN dim_customer dc ON dc.customer_key = f.customer_key
WHERE f.is_delivery_measurable = 1
GROUP BY d.year_month, dc.state;

-- Top products by revenue (overall rank and rank within category)
DROP VIEW IF EXISTS vw_top_products;
CREATE VIEW vw_top_products AS
WITH p AS (
    SELECT i.product_key, dp.product_id, dp.category_en,
           COUNT(*)                     AS units,
           COUNT(DISTINCT i.order_id)   AS orders,
           ROUND(SUM(i.price), 2)       AS revenue,
           ROUND(SUM(i.gross_profit), 2) AS gross_profit
    FROM fact_order_item i JOIN dim_product dp ON dp.product_key = i.product_key
    WHERE i.is_valid_sale = 1
    GROUP BY i.product_key, dp.product_id, dp.category_en
)
SELECT p.*,
       DENSE_RANK() OVER (ORDER BY revenue DESC)                          AS revenue_rank,
       DENSE_RANK() OVER (PARTITION BY category_en ORDER BY revenue DESC) AS rank_in_category,
       ROUND(revenue / SUM(revenue) OVER (), 4)                           AS revenue_share
FROM p;

-- RFM segmentation at customer (person) grain.
-- R and M: quintiles (NTILE 5). F: fixed bands because most Olist customers
-- buy once, which makes frequency quintiles meaningless (ties split arbitrarily).
DROP VIEW IF EXISTS vw_customer_rfm;
CREATE VIEW vw_customer_rfm AS
WITH snap AS (
    SELECT DATE(MAX(d.calendar_date), '+1 day') AS snapshot_date
    FROM fact_order f JOIN dim_date d ON d.date_key = f.purchase_date_key
),
base AS (
    SELECT f.customer_key,
           CAST(julianday((SELECT snapshot_date FROM snap)) - julianday(MAX(d.calendar_date)) AS INTEGER) AS recency_days,
           COUNT(*)              AS frequency,
           ROUND(SUM(f.items_revenue), 2) AS monetary
    FROM fact_order f JOIN dim_date d ON d.date_key = f.purchase_date_key
    WHERE f.is_valid_sale = 1
    GROUP BY f.customer_key
),
scored AS (
    SELECT b.*,
           NTILE(5) OVER (ORDER BY recency_days DESC, customer_key) AS r_score,   -- 5 = most recent
           CASE WHEN frequency >= 3 THEN 5 WHEN frequency = 2 THEN 3 ELSE 1 END AS f_score,
           NTILE(5) OVER (ORDER BY monetary, customer_key)          AS m_score    -- 5 = highest spend
    FROM base b
)
SELECT s.*,
       s.r_score || s.f_score || s.m_score AS rfm_code,
       CASE
           WHEN s.r_score >= 4 AND s.f_score >= 3 AND s.m_score >= 4 THEN 'Champions'
           WHEN s.f_score >= 3 AND s.r_score >= 3                    THEN 'Loyal'
           WHEN s.f_score >= 3                                       THEN 'At Risk Loyal'
           WHEN s.r_score >= 4 AND s.m_score >= 4                    THEN 'New High Value'
           WHEN s.r_score >= 4                                       THEN 'New'
           WHEN s.r_score = 3                                        THEN 'Needs Attention'
           WHEN s.m_score >= 4                                       THEN 'Cannot Lose (high spend, lapsed)'
           ELSE 'Hibernating'
       END AS rfm_segment
FROM scored s;
