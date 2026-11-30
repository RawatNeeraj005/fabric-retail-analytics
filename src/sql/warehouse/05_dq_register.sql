/* =============================================================================
   05_dq_register.sql - Fabric Warehouse wh_retail (T-SQL)
   DQ register used by the pipeline gate (pl_retail_daily: "Warehouse DQ register"
   and "DQ gate - quarantine rate"). Same rules as src/sql/sqlite/02_dq_quarantine.sql,
   which IS executed by tests/validate.py.
   Idempotent: inserts only (rule_id, record_key) pairs not already registered.
   STATUS: reference T-SQL, not executed.
   ============================================================================= */

IF OBJECT_ID('dq.[rule]') IS NULL
BEGIN
    CREATE TABLE dq.[rule] (rule_id VARCHAR(40) NOT NULL, table_name VARCHAR(60) NOT NULL,
                            severity VARCHAR(12) NOT NULL, description VARCHAR(300) NOT NULL);
    INSERT INTO dq.[rule] VALUES
     ('ORPHAN_ORDER_ITEM',      'order_items',    'quarantine', 'order_items row whose order_id is not in orders'),
     ('NON_POSITIVE_PRICE',     'order_items',    'quarantine', 'price <= 0'),
     ('DELIVERED_WITHOUT_DATE', 'orders',         'flag',       'delivered without customer delivery date; excluded from delivery KPIs'),
     ('PAYMENT_MISMATCH',       'order_payments', 'flag',       'payments differ from items + freight by more than 1.00'),
     ('PRODUCT_NULL_CATEGORY',  'products',       'fix',        'NULL category mapped to unknown'),
     ('MISSING_TRANSLATION',    'products',       'fix',        'no English translation; Portuguese name used'),
     ('DUPLICATE_REVIEW',       'order_reviews',  'fix',        'duplicate (review_id, order_id) collapsed');
END;
GO

IF OBJECT_ID('dq.quarantine') IS NULL
CREATE TABLE dq.quarantine (
    rule_id VARCHAR(40) NOT NULL, table_name VARCHAR(60) NOT NULL, severity VARCHAR(12) NOT NULL,
    record_key VARCHAR(100) NOT NULL, detail VARCHAR(400) NULL, detected_at DATETIME2(6) NOT NULL);
GO

CREATE OR ALTER PROCEDURE dq.usp_register_issues AS
BEGIN
    SET NOCOUNT ON;
    WITH issues AS (
        SELECT 'ORPHAN_ORDER_ITEM' AS rule_id, CONCAT(order_id, '#', order_item_id) AS record_key, 'order not found' AS detail
        FROM stg.order_items WHERE dq_orphan = 1
        UNION ALL
        SELECT 'NON_POSITIVE_PRICE', CONCAT(order_id, '#', order_item_id), CONCAT('price=', price)
        FROM stg.order_items WHERE dq_non_positive_price = 1
        UNION ALL
        SELECT 'DELIVERED_WITHOUT_DATE', order_id, NULL FROM stg.orders WHERE dq_delivered_without_date = 1
        UNION ALL
        SELECT 'PAYMENT_MISMATCH', p.order_id, CONCAT('paid=', p.paid, ' billed=', i.billed)
        FROM (SELECT order_id, SUM(payment_value) AS paid FROM stg.order_payments GROUP BY order_id) p
        JOIN (SELECT order_id, SUM(price + freight_value) AS billed FROM stg.order_items WHERE dq_orphan = 0 GROUP BY order_id) i
          ON i.order_id = p.order_id
        WHERE ABS(p.paid - i.billed) > 1.00
        UNION ALL
        SELECT 'PRODUCT_NULL_CATEGORY', product_id, NULL FROM stg.products WHERE category_pt = 'unknown'
        UNION ALL
        SELECT 'MISSING_TRANSLATION', product_id, category_pt FROM stg.products
        WHERE category_pt <> 'unknown' AND category_en = category_pt
    )
    INSERT INTO dq.quarantine (rule_id, table_name, severity, record_key, detail, detected_at)
    SELECT i.rule_id, r.table_name, r.severity, i.record_key, i.detail, SYSUTCDATETIME()
    FROM issues i
    JOIN dq.[rule] r ON r.rule_id = i.rule_id
    WHERE NOT EXISTS (SELECT 1 FROM dq.quarantine q WHERE q.rule_id = i.rule_id AND q.record_key = i.record_key);
END;
GO
