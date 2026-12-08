# Executive Retail Analytics Platform (Microsoft Fabric)

![Microsoft Fabric](https://img.shields.io/badge/Microsoft%20Fabric-Lakehouse%20%7C%20Warehouse-117865?style=flat) ![Power BI](https://img.shields.io/badge/Power%20BI-Direct%20Lake%20%7C%20TMDL-F2C811?style=flat&logo=powerbi&logoColor=black) ![SQL](https://img.shields.io/badge/SQL-T--SQL%20%7C%20SQLite-CC2927?style=flat) ![PySpark](https://img.shields.io/badge/PySpark-notebooks-E25A1C?style=flat&logo=apachespark&logoColor=white) ![Python](https://img.shields.io/badge/Python-pandas-3776AB?style=flat&logo=python&logoColor=white)

Executive, customer, supply-chain and product analytics for a marketplace retailer on Microsoft Fabric:
Lakehouse (bronze / silver) -> Warehouse (staging -> star schema -> KPI views) -> Direct Lake semantic model -> Power BI.

> **Portfolio / reference implementation.** Built on the public Kaggle dataset
> [`terencicp/e-commerce-dataset-by-olist-as-an-sqlite-database`](https://www.kaggle.com/datasets/terencicp/e-commerce-dataset-by-olist-as-an-sqlite-database)
> (Olist Brazilian e-commerce). The repository ships a small **synthetic** sample with the same schema; it does
> not contain or claim results from the full dataset. Numbers below were computed by `tests/validate.py` on the
> synthetic sample and have no business meaning.

Author: **Neeraj Rawat** · AI-Driven Data & Analytics Architect · Microsoft Fabric Specialist · [Portfolio site](https://rawatneeraj005.github.io/) · [All projects](https://github.com/RawatNeeraj005)

---

## Executive Summary

Leadership wants one place to see revenue, profit, customer value, retention, delivery reliability and the
products that drive the business. This repo delivers that as a Fabric reference build:

- **SQL layer** staging -> star schema -> KPI views, with a **DQ register and quarantine**, stable surrogate
  keys and **idempotent incremental upserts**. The SQLite version runs end to end in this repo
  (**33/33 automated checks pass**); a T-SQL version targets Fabric Warehouse.
- **KPI framework** for 8 KPI families (definition, formula, grain, owner, target placeholder):
  [KPIFramework.md](KPIFramework.md).
- **Direct Lake semantic model** in TMDL with 31 DAX measures, cohort retention matrix, RFM segments and
  regional RLS.
- **Four report areas**: Executive, Customer, Supply Chain, Product ([DashboardDesign.md](DashboardDesign.md)).

## 🧾 Project Summary

| Project Name | Tools / Technologies | Role | Domain | Data |
|---|---|---|---|---|
| Executive Retail Analytics Platform (Microsoft Fabric) | Microsoft Fabric (Lakehouse, Warehouse, Data Factory pipeline, Direct Lake), PySpark, T-SQL, SQLite, Power BI (DAX, TMDL, RLS), Python (pandas) | Analytics Engineer & BI Architect (solo build) | Retail / e-commerce marketplace: revenue, profit, CLV, cohort retention, RFM, delivery performance | `data/sample/` (synthetic Olist-shaped, seed 20180901): 11 CSV tables, 1,194 rows: orders 190, order_items 232, order_payments 196, order_reviews 185, customers 190, products 55, sellers 22, geolocation 61, category translation 15, leads_qualified 36, leads_closed 12; plus `olist_sample.sqlite` and a DQ injection manifest. |

## 🛠️ My Responsibilities

- Wrote Fabric notebooks `src/notebooks/nb_10_bronze_olist.py` (STRING bronze, snapshot idempotency, schema-drift check) and `nb_20_silver_olist.py` (typed silver, hash-based MERGE, soft deletes).
- Built the Warehouse T-SQL layer `src/sql/warehouse/01..05`: staging views, star schema with MERGE upserts, `rpt` KPI views, RLS and a DQ register.
- Mirrored the logic in SQLite (`src/sql/sqlite/01..04`) including a 7-rule DQ quarantine, so it runs end to end locally.
- Authored the Direct Lake semantic model in TMDL (`src/semantic-model/`): 31 DAX measures, cohort offset table, RFM-based `Customer Value` and the `Region Scope` RLS role.
- Wrote `tests/validate.py`: 33 checks covering DQ rule hits, fact grains, reconciliation, independent pandas recomputes, idempotent re-run (0 rows written) and an incremental batch.
- Defined the orchestration in `src/pipeline/pl_retail_daily.json` and rendered dashboard mockups with `screenshots/mockups/generate_mockups.py`.

## 🧗 Challenges & How I Solved Them

| Challenge | How I solved it |
|---|---|
| `customer_id` is issued per order, inflating customer counts | `dim_customer` modelled at person grain on `customer_unique_id` |
| Frequency quintiles split ties arbitrarily (most customers buy once) | NTILE quintiles for R and M, fixed frequency bands (1 / 2 / 3+) in `04_kpi_views.sql` |
| Re-runs rewriting every row bloat Delta history | Upserts update only when values changed; the validator asserts 0 rows written on a re-run |
| Payments and items do not always reconcile | Order flagged by the `PAYMENT_MISMATCH` rule and excluded from payment-mix KPIs, kept in revenue |
| Views can force Direct Lake to fall back to DirectQuery | Model-facing objects (`customer_value`, month-offset table) materialised as tables |

## 🧰 Tech Used

| Category | Tools |
|---|---|
| Platform (design, not deployed) | Microsoft Fabric Lakehouse, Warehouse, Data Factory pipeline JSON |
| Data engineering | PySpark / Delta notebooks, T-SQL (MERGE, RLS), SQLite (executed locally) |
| Semantic model / BI | Power BI Direct Lake model in TMDL, DAX, row-level security |
| Testing / tooling | Python (`sqlite3`, pandas) validator, matplotlib mockups |

## Business Problem

Olist connects small Brazilian merchants to large marketplaces. Its data is spread over 9 operational tables
(orders, items, payments, reviews, customers, sellers, products, geolocation, category translation) plus 2
marketing-funnel tables. Typical pain points the platform addresses:

- "Customers" are double counted: `customer_id` is issued **per order**; the person is `customer_unique_id`.
- Revenue is inconsistent: with or without freight, with or without cancelled orders.
- There is no cost data, so profit is guessed differently by every analyst.
- Late deliveries hurt review scores, but nobody tracks on-time performance by region.
- Marketing segments customers by intuition instead of behaviour (RFM).

Full requirements: [BusinessRequirements.md](BusinessRequirements.md).

## Architecture

```mermaid
flowchart LR
    SRC[olist.sqlite snapshot<br/>11 tables] --> CP[Data Factory<br/>Copy]
    CP --> LND[Lakehouse Files<br/>landing/olist/date/]
    LND --> BR[Bronze Delta<br/>STRING + snapshot date]
    BR --> SV[Silver Delta<br/>typed, hash MERGE,<br/>soft deletes]
    SV --> STG[Warehouse stg views]
    STG --> DQ[dq.quarantine<br/>DQ gate 1%]
    DQ --> DW[dw star schema<br/>MERGE upserts]
    DW --> RPT[rpt KPI views<br/>customer_value]
    DW --> SM[Direct Lake model<br/>31 measures, RLS]
    RPT --> SM
    SM --> PBI[Power BI<br/>Executive, Customer,<br/>Supply Chain, Product]
```

Details, environments and security: [Architecture.md](Architecture.md).

## Data Engineering Design

| Layer | Implementation | Load pattern |
|---|---|---|
| Landing | `Files/landing/olist/<snapshot_date>/olist.sqlite` | Copy activity, retries |
| Bronze | `bronze_<table>`, all STRING, `_snapshot_date`, `_ingested_at` | Append per snapshot, skip if snapshot already loaded, schema-drift check |
| Silver | `silver_<table>` typed (`try_cast`), `_row_hash` | Delta MERGE on natural key; update when hash changes; **soft delete** keys missing from the latest full snapshot; geolocation (no key) atomic overwrite |
| Staging | `stg.*` views (Warehouse) / `stg_*` views (SQLite) | Clean, de-duplicate reviews, collapse geolocation to one row per zip prefix |
| DQ | `dq.rule`, `dq.quarantine` | 7 rules: quarantine / flag / fix; pipeline fails if quarantine rate > 1% |
| Star schema | `dw.dim_*`, `dw.fact_*` | Stable surrogate keys, MERGE / `ON CONFLICT DO UPDATE ... WHERE changed` (0 rows written on a re-run) |
| KPI | `rpt.vw_*` + materialised `dw.customer_value` | Views for SQL users; tables for Direct Lake |

## Data Model

```mermaid
erDiagram
    DIM_DATE ||--o{ FACT_ORDER : purchase_date_key
    DIM_CUSTOMER ||--o{ FACT_ORDER : customer_key
    DIM_DATE ||--o{ FACT_ORDER_ITEM : purchase_date_key
    DIM_CUSTOMER ||--o{ FACT_ORDER_ITEM : customer_key
    DIM_PRODUCT ||--o{ FACT_ORDER_ITEM : product_key
    DIM_SELLER ||--o{ FACT_ORDER_ITEM : seller_key
    DIM_DATE ||--o{ FACT_PAYMENT : purchase_date_key
    DIM_CUSTOMER ||--o{ FACT_PAYMENT : customer_key
    DIM_CUSTOMER ||--|| CUSTOMER_VALUE : customer_key
```

- `fact_order_item` - one row per order item (revenue, freight, assumed COGS, gross profit).
- `fact_order` - one row per order (status, delivery timing, on-time flag, review score, nth order of the person).
- `fact_payment` - one row per payment (type, installments, value).
- `dim_customer` at **person** grain (`customer_unique_id`) with cohort month; `customer_value` holds RFM + CLV.

Column-level definitions: [DataDictionary.md](DataDictionary.md).

## Implementation

### Implementation Guide (reproduce locally)

Requires Python 3.11+ (tested with Python 3.13.17, SQLite 3.50.4 on Windows).

```bash
cd fabric-retail-analytics
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt            # pandas (cross-checks only)
python data/generate_sample.py             # data/sample/olist_sample.sqlite + CSVs (seeded)
python tests/validate.py                   # runs src/sql/sqlite/01..04 + 33 checks
```

`tests/validate.py` (output of my run: [tests/last_run_output.txt](tests/last_run_output.txt)):

1. Checks the generator is deterministic.
2. Runs `01_staging` -> `02_dq_quarantine` -> `03_star_schema` -> `04_kpi_views` on a copy of the sample.
3. Asserts each injected defect is registered by the right DQ rule, fact grains, FK integrity, revenue and
   payment reconciliation, cohort and RFM completeness.
4. Recomputes revenue, AOV, on-time % and repeat rate **independently in pandas** and compares.
5. Re-runs the whole layer and asserts **0 rows written** (idempotency), then applies an incremental batch
   (3 new orders, one from a returning customer; one shipped order delivered) and asserts appends, in-place
   updates and unchanged surrogate keys.

To explore the KPI views interactively after a run, open a copy of the sample and run the SQL files:

```bash
python -c "import sqlite3,shutil; shutil.copy('data/sample/olist_sample.sqlite','scratch.sqlite'); c=sqlite3.connect('scratch.sqlite'); [c.executescript(open(f'src/sql/sqlite/{f}').read()) for f in ['01_staging.sql','02_dq_quarantine.sql','03_star_schema.sql','04_kpi_views.sql']]; print(c.execute('select * from vw_kpi_monthly limit 5').fetchall())"
```

### Deploy to Fabric (manual, not automated here)

1. Create lakehouse `lh_retail`, warehouse `wh_retail`; upload `olist.sqlite` to `Files/landing/olist/<date>/`.
2. Import and run `src/notebooks/nb_10_bronze_olist.py` then `nb_20_silver_olist.py`.
3. Run `src/sql/warehouse/01..05` in `wh_retail`, then `EXEC dq.usp_register_issues; EXEC etl.usp_load_all;`.
4. Create `pl_retail_daily` from `src/pipeline/pl_retail_daily.json` (replace `<...-guid>`).
5. Deploy `src/semantic-model/` (Fabric Git integration or Tabular Editor) and build pages per DashboardDesign.md.

**Not executed in this repo:** notebooks, T-SQL, pipeline JSON and TMDL (no Fabric workspace used). The T-SQL
mirrors the executed SQLite logic; `02_star_schema.sql` shows the full MERGE pattern for `dim_customer` and
`fact_order_item`, and states that the remaining loads follow the same pattern.

### Dashboard mockups

These PNGs are design mockups, not Power BI screenshots. They follow the page layouts in the dashboard design doc and every number on them is computed from the synthetic sample by `screenshots/mockups/generate_mockups.py`, which runs the SQLite SQL layer in `src/sql/sqlite/01..04` (the files `tests/validate.py` runs), executed on an in-memory copy of `data/sample/olist_sample.sqlite`. The canvas is deliberately neutral (no product UI, logos or fonts) and each image carries a "Design mockup - synthetic sample data" footer. Charts follow a shared standard: one value axis per chart, so dual-axis visuals in the design doc are drawn as stacked single-axis panels, and pie tiles as segmented bars.

```bash
pip install -r requirements.txt matplotlib
python screenshots/mockups/generate_mockups.py   # writes screenshots/mockups/*.png (3200 x 1800, 16:9)
```

**Executive Overview**

![Executive Overview - design mockup](screenshots/mockups/pbi_mock_01_executive.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Customer Analytics - cohort retention and RFM**

![Customer Analytics - cohort retention and RFM - design mockup](screenshots/mockups/pbi_mock_02_customer_cohort_rfm.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Supply Chain - delivery performance**

![Supply Chain - delivery performance - design mockup](screenshots/mockups/pbi_mock_03_supply_chain.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Product Analytics**

![Product Analytics - design mockup](screenshots/mockups/pbi_mock_04_product.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

## KPIs

| KPI | Formula (summary) | Grain |
|---|---|---|
| Revenue | `SUM(order_items.price)` for orders not `canceled`/`unavailable`; freight excluded; purchase date | order item |
| Gross Profit | `Revenue - assumed COGS`; COGS = `price x cost_ratio(category)`, default 0.60 (**assumption: Olist has no cost data**) | order item |
| Average Order Value | `Revenue / valid orders` | order |
| Customer Lifetime Value | Historical: gross profit per person to date. Predicted 24m: historical GP + AOV x margin x expected future orders (heuristic) | person |
| Retention (cohort) | Active customers in month N / cohort size; cohort = month of first valid order | cohort x month offset |
| Delivery Performance | On-time % = delivered on/before estimated date / delivered orders with a delivery date; avg delivery days; avg days late | order |
| Top Products | Revenue rank (dense), rank within category, revenue share | product |
| Customer Segments (RFM) | R and M quintiles, F fixed bands (1 / 2 / 3+), 8 rule-based segments | person |

Full framework with owners and target placeholders: [KPIFramework.md](KPIFramework.md).

On the synthetic sample (after the incremental batch) the validation run computed: revenue 24,995.73,
gross profit 9,757.24 (39.0% margin under the assumed cost ratios), AOV 131.56, on-time delivery 83.7%.
These come from the generator and say nothing about Olist.

## Business Value / Impact

What the platform enables (expected outcomes, to be measured after deployment):

- A **single revenue and customer definition** for executives (person, not order-level customer IDs).
- **Margin conversations grounded in explicit assumptions** that finance can replace with real costs.
- **Retention and CLV** to size marketing spend per segment instead of blanket campaigns.
- **Delivery reliability by state** linked to review scores, to prioritise logistics partners.
- **Product focus**: top-N and category share to guide assortment and seller recruitment.
- Target (placeholder for the business owner): KPI pack refreshed daily before 07:00 BRT.

## Lessons Learned

- **Know your grain traps.** Olist's `customer_id` per order would inflate customer counts and break
  retention; modelling `dim_customer` on `customer_unique_id` is the single most important decision.
- **Quintiles fail on skewed frequency.** Most customers buy once, so NTILE on frequency splits ties
  arbitrarily; fixed frequency bands are honest.
- **Upserts must be "update only if changed"** - otherwise every run rewrites every row, bloats Delta
  history and makes incremental refreshes expensive. The test asserts zero writes on a re-run.
- **Payments and items do not always reconcile**; flag the order (exclude from payment-mix KPIs) rather
  than drop it from revenue.
- **Direct Lake and views**: materialise model-facing objects (`customer_value`, `dim_month_offset`) as
  tables to avoid DirectQuery fallback.

## 🎯 Key Takeaways

- Find the grain traps (per-order customer IDs) before building any KPI.
- Idempotent, change-only upserts are testable: assert zero writes on a re-run.
- Design for Direct Lake by materialising what the model reads.

## Dataset Information

- **Kaggle slug:** `terencicp/e-commerce-dataset-by-olist-as-an-sqlite-database` (title: "E-commerce dataset by Olist (SQLite)")
- **URL:** https://www.kaggle.com/datasets/terencicp/e-commerce-dataset-by-olist-as-an-sqlite-database
- **Licence:** see Kaggle page (the Kaggle API metadata listed CC BY-NC 4.0 when checked on 2026-11-30;
  non-commercial use only).
- **Schema verified from Kaggle page:** the file is `olist.sqlite` (about 113 MB); table and column names were
  taken from the ERD image on the dataset page: `customers`, `geolocation`, `order_items`, `order_payments`,
  `order_reviews`, `orders`, `product_category_name_translation`, `products`, `sellers`, `leads_qualified`,
  `leads_closed`, including the source spellings `product_name_lenght` and `product_description_lenght`.
- **Not verified:** SQLite column data types and row counts (download requires authentication).
- **Original sources** (per the dataset page): `olistbr/brazilian-ecommerce` and `olistbr/marketing-funnel-olist`.
- **Sample:** `data/sample/` is synthetic (seed 20180901) with injected defects listed in
  `dq_injection_manifest.json`. Marketing-funnel tables are generated for schema fidelity but not used by KPIs.

## Repository Structure

```
fabric-retail-analytics/
|-- README.md                 this file
|-- BusinessRequirements.md   stakeholders, questions, functional and non-functional requirements
|-- KPIFramework.md           KPI definitions, formulas, grain, owner, target placeholders
|-- Architecture.md           Fabric architecture, environments, security, performance
|-- DataDictionary.md         source, staging and star-schema column definitions
|-- DashboardDesign.md        semantic model, DAX, page-by-page design and wireframes
|-- CaseStudy.md              narrative case study
|-- requirements.txt
|-- data/
|   |-- generate_sample.py    seeded synthetic generator
|   `-- sample/               olist_sample.sqlite, one CSV per table, DQ manifest
|-- src/
|   |-- sql/sqlite/           01_staging, 02_dq_quarantine, 03_star_schema, 04_kpi_views (executed)
|   |-- sql/warehouse/        T-SQL: staging, star schema + MERGE procs, KPI views, RLS, DQ register
|   |-- notebooks/            nb_10_bronze_olist, nb_20_silver_olist (PySpark)
|   |-- pipeline/             pl_retail_daily.json
|   `-- semantic-model/       TMDL tables, relationships, measures, RLS role
|-- tests/
|   |-- validate.py           33 checks
|   `-- last_run_output.txt
|-- screenshots/README.md     screenshots to capture + wireframes; mockups/ = rendered design mockups
|-- LICENSE                   MIT
`-- .gitignore
```

Related: [fabric-transportation-analytics](https://github.com/RawatNeeraj005/fabric-transportation-analytics) |
[customer-360-analytics](https://github.com/RawatNeeraj005/customer-360-analytics)

---
<sub>Part of <b>Neeraj Rawat's</b> data & AI portfolio. Hands-on implementations live on <a href="https://github.com/RawatNeeraj005">RawatNeeraj005</a>; flagship reference architectures (Microsoft Fabric, AI conversational BI, manufacturing, AWS) live on <a href="https://github.com/NeerajRawatDataAnalyst">NeerajRawatDataAnalyst</a>. All datasets in this repository are synthetic or public samples; no employer or client data is used.</sub>
