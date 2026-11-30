-- =============================================================================
-- 02_dq_quarantine.sql   (SQLite - executed by tests/validate.py)
-- Data-quality register. Each rule has a severity:
--   quarantine : record is excluded from the star schema
--   flag       : record is loaded, but excluded from the KPI it would distort
--   fix        : record is loaded with a documented default ('unknown' category)
-- Idempotent: INSERT OR IGNORE on (rule_id, table_name, record_key).
-- =============================================================================

CREATE TABLE IF NOT EXISTS dq_rule (
    rule_id      TEXT PRIMARY KEY,
    table_name   TEXT NOT NULL,
    severity     TEXT NOT NULL CHECK (severity IN ('quarantine', 'flag', 'fix')),
    description  TEXT NOT NULL
);

INSERT OR IGNORE INTO dq_rule VALUES
 ('ORPHAN_ORDER_ITEM',      'order_items',    'quarantine', 'order_items row whose order_id is not in orders'),
 ('NON_POSITIVE_PRICE',     'order_items',    'quarantine', 'price <= 0'),
 ('DELIVERED_WITHOUT_DATE', 'orders',         'flag',       'status delivered but order_delivered_customer_date is NULL; excluded from delivery KPIs'),
 ('PAYMENT_MISMATCH',       'order_payments', 'flag',       'SUM(payment_value) differs from SUM(price + freight) by more than 1.00; excluded from payment-mix KPIs only'),
 ('PRODUCT_NULL_CATEGORY',  'products',       'fix',        'NULL product_category_name mapped to unknown'),
 ('MISSING_TRANSLATION',    'products',       'fix',        'category has no English translation; Portuguese name used'),
 ('DUPLICATE_REVIEW',       'order_reviews',  'fix',        'duplicate (review_id, order_id) rows collapsed to one');

CREATE TABLE IF NOT EXISTS dq_quarantine (
    rule_id      TEXT NOT NULL REFERENCES dq_rule(rule_id),
    table_name   TEXT NOT NULL,
    record_key   TEXT NOT NULL,
    detail       TEXT,
    detected_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (rule_id, table_name, record_key)
);

INSERT OR IGNORE INTO dq_quarantine (rule_id, table_name, record_key, detail)
SELECT 'ORPHAN_ORDER_ITEM', 'order_items', order_id || '#' || order_item_id, 'order not found'
FROM stg_order_items WHERE dq_orphan = 1;

INSERT OR IGNORE INTO dq_quarantine (rule_id, table_name, record_key, detail)
SELECT 'NON_POSITIVE_PRICE', 'order_items', order_id || '#' || order_item_id, 'price=' || price
FROM stg_order_items WHERE dq_non_positive_price = 1;

INSERT OR IGNORE INTO dq_quarantine (rule_id, table_name, record_key, detail)
SELECT 'DELIVERED_WITHOUT_DATE', 'orders', order_id, NULL
FROM stg_orders WHERE dq_delivered_without_date = 1;

INSERT OR IGNORE INTO dq_quarantine (rule_id, table_name, record_key, detail)
SELECT 'PAYMENT_MISMATCH', 'order_payments', p.order_id,
       'paid=' || ROUND(p.paid, 2) || ' items+freight=' || ROUND(i.billed, 2)
FROM (SELECT order_id, SUM(payment_value) AS paid FROM stg_order_payments GROUP BY order_id) p
JOIN (SELECT order_id, SUM(price + freight_value) AS billed FROM stg_order_items
      WHERE dq_orphan = 0 GROUP BY order_id) i ON i.order_id = p.order_id
WHERE ABS(p.paid - i.billed) > 1.00;

INSERT OR IGNORE INTO dq_quarantine (rule_id, table_name, record_key, detail)
SELECT 'PRODUCT_NULL_CATEGORY', 'products', product_id, NULL FROM stg_products WHERE dq_null_category = 1;

INSERT OR IGNORE INTO dq_quarantine (rule_id, table_name, record_key, detail)
SELECT 'MISSING_TRANSLATION', 'products', product_id, category_pt FROM stg_products WHERE dq_missing_translation = 1;

INSERT OR IGNORE INTO dq_quarantine (rule_id, table_name, record_key, detail)
SELECT 'DUPLICATE_REVIEW', 'order_reviews', review_id || '#' || order_id, COUNT(*) || ' rows'
FROM order_reviews GROUP BY review_id, order_id HAVING COUNT(*) > 1;
