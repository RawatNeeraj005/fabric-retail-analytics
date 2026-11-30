# Business Requirements - Executive Retail Analytics Platform

Scenario: a marketplace retailer (modelled on the public Olist dataset) wants a governed analytics platform.
Stakeholders are roles in a fictional organisation; requirements are written as they would be for a real
engagement.

## 1. Objectives

1. Give executives a single, trusted view of revenue, profit and order volume.
2. Understand customer value and retention to steer marketing spend.
3. Monitor delivery reliability and its effect on customer satisfaction.
4. Identify the products and categories that drive revenue and margin.

## 2. Stakeholders

| Role | Interest | Primary report area |
|---|---|---|
| CEO / Executive team | Growth, profitability | Executive |
| Head of Finance | Revenue, gross profit, margin assumptions | Executive |
| CRM Lead / Marketing | CLV, retention, segments | Customer |
| Head of Logistics | On-time delivery, delivery days by region | Supply Chain |
| Category Managers | Top products, category mix | Product |
| Regional Managers | Their region only | All (RLS) |
| Data Platform team | Freshness, data quality | Data quality page / alerts |

## 3. Business questions

| ID | Question | KPI(s) | Area |
|---|---|---|---|
| Q1 | How are revenue and gross profit trending month over month and year over year? | Revenue, Gross Profit, Margin, YoY % | Executive |
| Q2 | Is growth driven by more orders or bigger baskets? | Orders, AOV | Executive |
| Q3 | How much value does a customer generate, and how does it differ by state and cohort? | Historical / Predicted CLV | Customer |
| Q4 | What share of each monthly cohort comes back, and when? | Cohort retention | Customer |
| Q5 | Which customers are champions, which are slipping away? | RFM segments | Customer |
| Q6 | Are we delivering on time, and where are we late? | On-time %, avg delivery days, days late | Supply Chain |
| Q7 | Do late deliveries hurt review scores? | On-time vs avg review score | Supply Chain |
| Q8 | Which products and categories drive revenue and margin? | Top products, revenue share, GP | Product |
| Q9 | How do customers pay (type, installments)? | Payment mix | Executive / Customer |

## 4. Functional requirements

| ID | Requirement | Priority | Acceptance criteria |
|---|---|---|---|
| FR-01 | Daily load of the Olist snapshot into the lakehouse | Must | New snapshot visible in silver; re-running a snapshot loads nothing twice |
| FR-02 | Customers counted as persons (`customer_unique_id`) | Must | `dim_customer` row count = distinct `customer_unique_id` (tested) |
| FR-03 | Revenue excludes freight and canceled/unavailable orders | Must | KPI view revenue = independent recomputation (tested) |
| FR-04 | Gross profit from a maintainable cost-ratio table | Must | Changing a ratio and re-running updates only affected items |
| FR-05 | Monthly cohort retention matrix with offsets 0-24 | Must | Month 0 = 100% for every cohort (tested) |
| FR-06 | RFM segment for every buying customer | Must | No customer without a segment (tested) |
| FR-07 | On-time delivery excludes orders that cannot be measured | Must | Delivered-without-date orders excluded (tested) |
| FR-08 | Top N products overall and within category | Should | Ranks dense, shares sum to 100% (tested) |
| FR-09 | Data-quality register with rule, severity and record key | Must | Each injected defect registered by its rule (tested) |
| FR-10 | Regional row-level security | Must | Regional manager sees only their region; totals per region sum to the unrestricted total |
| FR-11 | KPI definitions visible in the report | Should | Info tooltip per KPI from KPIFramework.md |
| FR-12 | Marketing-funnel (lead) analysis | Could | Out of scope for v1; tables landed for future use |

## 5. Non-functional requirements

| ID | Area | Requirement |
|---|---|---|
| NFR-01 | Freshness | Data available by `[TARGET_TIME]` BRT daily (placeholder) |
| NFR-02 | Idempotency | Any load step can be re-run without duplicates or unnecessary rewrites (tested: 0 rows written on re-run) |
| NFR-03 | Data quality | Pipeline stops if quarantined items exceed 1% of the batch |
| NFR-04 | Performance | Report visuals under 2 s at full dataset volume (design target, to be measured) |
| NFR-05 | Security | RLS by region; cost/profit columns restricted to finance in SQL (CLS) |
| NFR-06 | Privacy | No personal names or contact data exist in the dataset; zip prefixes and city are the most granular location; review free text is not loaded into the model |
| NFR-07 | Maintainability | KPI changes ship as one PR: KPIFramework.md + SQL view + DAX measure + passing tests |
| NFR-08 | Licence | Dataset is CC BY-NC 4.0 per Kaggle metadata - non-commercial use only |

## 6. Out of scope (v1)

- Olist commission / take-rate revenue (no fee data).
- Real product cost (assumption table used instead).
- Seller acquisition funnel analytics (lead tables landed only).
- Review text sentiment analysis.

## 7. Open questions for the business owner

1. Confirm cost ratios per category or provide real COGS.
2. Confirm revenue recognition on purchase date (vs. delivery date).
3. Confirm segment names and actions for marketing.
4. Provide targets for every `[TARGET_*]` placeholder in KPIFramework.md.
