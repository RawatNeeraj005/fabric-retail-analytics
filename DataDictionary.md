# Data Dictionary - Executive Retail Analytics Platform

Source schema verified from the ERD on the Kaggle dataset page
(`terencicp/e-commerce-dataset-by-olist-as-an-sqlite-database`). Data types for the source are **not**
verified (download requires authentication); types below are those used by the synthetic sample.

## 1. Source tables (olist.sqlite)

### orders
| Column | Type (sample) | Description |
|---|---|---|
| order_id | TEXT | Order identifier (PK) |
| customer_id | TEXT | Customer key **for this order** (FK customers; one per order) |
| order_status | TEXT | delivered, shipped, canceled, unavailable, invoiced, processing, created, approved |
| order_purchase_timestamp | TEXT | Purchase timestamp `YYYY-MM-DD HH:MM:SS` |
| order_approved_at | TEXT | Payment approval timestamp |
| order_delivered_carrier_date | TEXT | Hand-over to carrier |
| order_delivered_customer_date | TEXT | Delivery to customer (NULL if not delivered) |
| order_estimated_delivery_date | TEXT | Estimated delivery date shown at purchase |

### order_items
| Column | Type | Description |
|---|---|---|
| order_id | TEXT | FK orders |
| order_item_id | INTEGER | Sequence within order (1..n); PK with order_id |
| product_id | TEXT | FK products |
| seller_id | TEXT | FK sellers |
| shipping_limit_date | TEXT | Seller shipping deadline |
| price | REAL | Item price (BRL) |
| freight_value | REAL | Freight charged for the item (BRL) |

### order_payments
| Column | Type | Description |
|---|---|---|
| order_id | TEXT | FK orders |
| payment_sequential | INTEGER | Sequence when an order uses several payments; PK with order_id |
| payment_type | TEXT | credit_card, boleto, voucher, debit_card |
| payment_installments | INTEGER | Number of installments |
| payment_value | REAL | Amount (BRL) |

### order_reviews
| Column | Type | Description |
|---|---|---|
| review_id | TEXT | Review identifier (not unique in source; duplicates exist) |
| order_id | TEXT | FK orders |
| review_score | INTEGER | 1-5 |
| review_comment_title | TEXT | Free text (not modelled) |
| review_comment_message | TEXT | Free text (not modelled) |
| review_creation_date | TEXT | Survey sent date |
| review_answer_timestamp | TEXT | Answer timestamp |

### customers
| Column | Type | Description |
|---|---|---|
| customer_id | TEXT | One per order (PK) |
| customer_unique_id | TEXT | The person - grain of `dim_customer` |
| customer_zip_code_prefix | TEXT/INTEGER | First 5 digits of zip |
| customer_city | TEXT | City |
| customer_state | TEXT | State (UF) |

### products
| Column | Type | Description |
|---|---|---|
| product_id | TEXT | PK |
| product_category_name | TEXT | Category (Portuguese); NULL for some products |
| product_name_lenght | INTEGER | Name length in characters (**source spelling**) |
| product_description_lenght | INTEGER | Description length (**source spelling**) |
| product_photos_qty | INTEGER | Number of photos |
| product_weight_g | INTEGER | Weight, grams |
| product_length_cm / product_height_cm / product_width_cm | INTEGER | Dimensions, cm |

### sellers
| Column | Type | Description |
|---|---|---|
| seller_id | TEXT | PK |
| seller_zip_code_prefix | TEXT/INTEGER | Zip prefix |
| seller_city | TEXT | City |
| seller_state | TEXT | State |

### geolocation
| Column | Type | Description |
|---|---|---|
| geolocation_zip_code_prefix | TEXT/INTEGER | Zip prefix (**many rows per prefix**) |
| geolocation_lat / geolocation_lng | REAL | Coordinates |
| geolocation_city / geolocation_state | TEXT | City, state |

### product_category_name_translation
| Column | Type | Description |
|---|---|---|
| product_category_name | TEXT | Portuguese category (PK) |
| product_category_name_english | TEXT | English category |

### leads_qualified / leads_closed (marketing funnel - landed, not modelled in v1)
`leads_qualified`: mql_id, first_contact_date, landing_page_id, origin.
`leads_closed`: mql_id, seller_id, sdr_id, sr_id, won_date, business_segment, lead_type,
lead_behaviour_profile, has_company, has_gtin, average_stock, business_type,
declared_product_catalog_size, declared_monthly_revenue.

## 2. Staging (stg_* / stg.*)

| View | Grain | Key transformations |
|---|---|---|
| stg_orders | order | lower-case status; `purchase_date`; `is_valid_sale`; `dq_delivered_without_date` |
| stg_customers | customer_id | zip prefix zero-padded to 5; city lower; state upper |
| stg_order_items | order item | numeric casts; `dq_orphan`; `dq_non_positive_price` |
| stg_order_payments | payment | casts; lower-case type |
| stg_order_reviews | (review_id, order_id) | duplicate rows removed (latest answer kept) |
| stg_products | product | `category_en` = translation, else Portuguese, else `unknown`; spelling fixed to `_length` |
| stg_sellers | seller | as customers |
| stg_geolocation | zip prefix | average lat/lng; most frequent city/state |

## 3. Star schema

### dim_customer (grain: person)
| Column | Description |
|---|---|
| customer_key | Surrogate key, stable (never renumbered) |
| customer_unique_id | Natural key |
| zip_prefix, city, state | From the person's latest order |
| region | Brazilian macro-region derived from state (Southeast, South, Northeast, Center-West, North) |
| first_order_date | First **valid** order date |
| cohort_month | `YYYY-MM` of first valid order |

### dim_product
product_key (surrogate), product_id, category_pt, category_en, weight_g, volume_cm3 (= L x H x W), photos_qty.

### dim_seller
seller_key (surrogate), seller_id, zip_prefix, city, state, latitude, longitude (from stg_geolocation).

### dim_date
date_key (yyyymmdd), calendar_date, calendar_year, calendar_quarter, month_number, year_month,
day_of_week_iso (1 = Monday), is_weekend. Range 2016-01-01 to 2019-12-31.

### fact_order_item (grain: order item)
| Column | Description |
|---|---|
| order_id, order_item_id | Natural PK |
| purchase_date_key, customer_key, product_key, seller_key | FKs |
| order_status, is_valid_sale | From order |
| price, freight_value | BRL |
| est_cogs | `ROUND(price x cost_ratio, 2)` - **assumption** |
| gross_profit | `price - est_cogs` |

### fact_order (grain: order)
| Column | Description |
|---|---|
| order_id | PK |
| purchase_date_key, customer_key | FKs |
| order_status, is_valid_sale | |
| customer_order_number | nth valid order of the person (NULL if not a valid sale) |
| item_count, items_revenue, freight_value, gross_profit | Aggregated from fact_order_item |
| payment_value, primary_payment_type, max_installments | From payments (primary = largest payment) |
| estimated_delivery_date, delivered_date | |
| delivery_days | Purchase to delivery, fractional days |
| days_vs_estimate | `delivered_date - estimated_date` (negative = early) |
| is_on_time | 1/0, NULL when not measurable |
| is_delivery_measurable | delivered **and** delivery date present |
| dq_payment_mismatch | 1 when registered by rule PAYMENT_MISMATCH |
| review_score | Average score of the order's de-duplicated reviews |

### fact_payment (grain: payment)
order_id, payment_sequential (PK), purchase_date_key, customer_key, payment_type, payment_installments, payment_value.

### customer_value (grain: buying person) - Warehouse serving table
customer_key, recency_days, frequency, monetary, r_score, f_score, m_score, rfm_code, rfm_segment,
historical_clv_gp, predicted_clv_24m_gp.

### Config and DQ
| Table | Columns |
|---|---|
| cfg_category_cost_ratio | category_en (PK), cost_ratio, note - **illustrative** |
| dq_rule | rule_id, table_name, severity (quarantine/flag/fix), description |
| dq_quarantine | rule_id, table_name, record_key, detail, detected_at |

## 4. KPI views

| View | Grain | Main columns |
|---|---|---|
| vw_kpi_monthly | year_month | orders, customers, revenue, gmv, gross_profit, gross_margin_pct, aov, first_orders, repeat_orders |
| vw_customer_clv | person | orders, historical_revenue, historical_clv_gp, customer_aov, tenure_months, expected_future_orders_24m, predicted_clv_24m_gp |
| vw_cohort_retention | cohort x offset | cohort_size, active_customers, retention_pct |
| vw_delivery_performance | year_month x state | delivered_orders, on_time_orders, on_time_pct, avg_delivery_days, avg_days_late_when_late, avg_review_score |
| vw_top_products | product | units, orders, revenue, gross_profit, revenue_rank, rank_in_category, revenue_share |
| vw_customer_rfm | person | recency_days, frequency, monetary, r/f/m scores, rfm_code, rfm_segment |
