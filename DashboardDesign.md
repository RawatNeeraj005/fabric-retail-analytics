# Dashboard Design - Executive Retail Analytics Platform

Power BI solution: Direct Lake semantic model (`src/semantic-model/definition/`, TMDL) and a four-area report.
Designed, not rendered - see `screenshots/README.md` for the capture list.

## 1. Semantic model

| Table | Type | Grain / role |
|---|---|---|
| Orders | Fact | Order (all statuses); hosts 29 measures (Direct Lake cannot host a calculated measure table) |
| Order Items | Fact | Order item; revenue, freight, COGS, gross profit |
| Payments | Fact | Payment; 2 measures |
| Customer | Dimension | Person (`customer_unique_id`), region, cohort month |
| Customer Value | Dimension-like | One row per buying person: RFM + CLV (materialised in the Warehouse) |
| Product, Seller, Date | Dimensions | |
| Cohort Offset | Disconnected | 0-24 month axis for the retention matrix |
| Security User Region | Hidden | RLS mapping |

Relationships: 9, all many-to-one, single direction. Product filters reach `Order Items` but not `Orders`
on purpose: order-grain KPIs (on-time, AOV) are not attributable to one product in multi-item orders. If a
product-filtered AOV is needed, it is computed from `Order Items` (`DIVIDE([Revenue], DISTINCTCOUNT('Order Items'[order_id]))`).

### Measures by display folder (31)

| Folder | Measures |
|---|---|
| Executive | Order Count, Revenue, GMV, Gross Profit, Gross Margin %, AOV, Revenue PY, Revenue YoY %, Revenue MoM % |
| Customer | Customers, New Customers, Repeat Customer Rate %, Historical CLV (GP), Predicted CLV 24m (GP) |
| Retention | Cohort Size, Cohort Active Customers, Retention % |
| Delivery | Delivered Orders (measurable), On-Time Delivery %, Avg Delivery Days, Avg Days Late (late orders), Avg Review Score |
| Product | Units Sold, Product Revenue Rank, Revenue Share %, Top N Revenue |
| Segmentation | Customers in Segment, Segment Revenue Share % |
| Data Quality | Payment Mismatch Orders |
| Payments | Payment Value, Avg Installments |

### Key DAX

```dax
Revenue =
CALCULATE ( SUM ( 'Order Items'[price] ), 'Order Items'[is_valid_sale] = TRUE () )

Customers =                                   -- persons, not Olist customer_id
CALCULATE ( DISTINCTCOUNT ( Orders[customer_key] ), Orders[is_valid_sale] = TRUE () )

Cohort Active Customers =
VAR Offset      = SELECTEDVALUE ( 'Cohort Offset'[month_offset] )
VAR CohortStart = DATEVALUE ( SELECTEDVALUE ( Customer[cohort_month] ) & "-01" )
RETURN
    IF ( NOT ISBLANK ( Offset ) && NOT ISBLANK ( CohortStart ),
        CALCULATE ( DISTINCTCOUNT ( Orders[customer_key] ),
            Orders[is_valid_sale] = TRUE (),
            DATESBETWEEN ( 'Date'[calendar_date], EDATE ( CohortStart, Offset ), EOMONTH ( CohortStart, Offset ) ) ) )

Retention % = DIVIDE ( [Cohort Active Customers], [Cohort Size] )

On-Time Delivery % =
DIVIDE ( CALCULATE ( COUNTROWS ( Orders ), Orders[is_on_time] = TRUE () ), [Delivered Orders (measurable)] )

Top N Revenue =
VAR TopProducts = TOPN ( 10, ALLSELECTED ( Product[product_id] ), [Revenue], DESC )
RETURN CALCULATE ( [Revenue], KEEPFILTERS ( TopProducts ) )
```

Blank-key note: all fact keys are NOT NULL in the Warehouse and quarantined items never load, so
`DISTINCTCOUNT` does not count a blank member; `DISTINCTCOUNTNOBLANK` would be required if nullable keys
were ever allowed.

### RLS

Role `Region Scope`: `Customer[region] IN` regions mapped to `USERPRINCIPALNAME()`. Filters Orders, Order
Items, Payments and Customer Value through Customer. Validation: for each region, KPI totals under the role
must sum to the unrestricted totals.

## 2. Report pages

Global: top bar with Date (year-month range), Region, State, Category slicers; KPI tooltips show the
definition from KPIFramework.md; assumption-driven visuals carry the subtitle "estimated".

### 2.1 Executive Overview

```
+------------------------------------------------------------------------------------+
| Year-month [2017-01 .. 2018-08]   Region [All]   State [All]   Category [All]       |
+------------+------------+------------+-------------+------------+------------------+
| Revenue    | Gross      | Gross      | Orders      | AOV        | Customers        |
| YoY %      | Profit*    | Margin %*  | MoM %       |            |                  |
+------------+------------+------------+-------------+------------+------------------+
| Revenue and Gross Profit* by month (column + line), PY as dashed line              |
+------------------------------------------+-----------------------------------------+
| Revenue by state (filled map / bar)      | Orders vs AOV by month (combo)          |
+------------------------------------------+-----------------------------------------+
| Payment mix: type share + avg installments (100% bar)                               |
+------------------------------------------------------------------------------------+
  * estimated - assumed cost ratios
```
Answers Q1, Q2, Q9.

### 2.2 Customer Analytics

```
+-----------------+-------------------+----------------------+-------------------------+
| Customers       | New Customers     | Repeat Customer      | Historical CLV (GP)     |
|                 |                   | Rate %               | Predicted CLV 24m (GP)* |
+-----------------+-------------------+----------------------+-------------------------+
| Cohort retention matrix: rows = cohort_month, columns = month_offset 0..12,          |
| values = Retention %, heat colouring; cohort size in first column                    |
+-------------------------------------------+------------------------------------------+
| RFM segments: treemap (Customers in       | Segment table: segment | customers |      |
| Segment), colour = Segment Revenue Share  | revenue share | avg CLV | action        |
+-------------------------------------------+------------------------------------------+
```
Answers Q3, Q4, Q5. Drill-through to "Segment detail" (R/F/M score distribution, top states).

### 2.3 Supply Chain

```
+-----------------+--------------------+--------------------------+---------------------+
| On-Time         | Avg Delivery Days  | Avg Days Late            | Avg Review Score    |
| Delivery %      |                    | (late orders)            |                     |
+-----------------+--------------------+--------------------------+---------------------+
| On-Time % and Avg Delivery Days by month (line, dual axis)                             |
+-------------------------------------------+-------------------------------------------+
| On-Time % by customer state (bar, sorted) | Review score by on-time vs late (column)  |
+-------------------------------------------+-------------------------------------------+
| Seller state -> customer state delivery days matrix                                   |
+---------------------------------------------------------------------------------------+
```
Answers Q6, Q7. Note: only measurable deliveries count; excluded orders shown in the DQ tooltip.

### 2.4 Product Analytics

```
+-----------------+-------------------+-----------------------+-------------------------+
| Units Sold      | Revenue           | Top 10 Revenue share  | Gross Margin %*         |
+-----------------+-------------------+-----------------------+-------------------------+
| Top 10 products: product_id | category | units | revenue | GP* | rank | share           |
+-------------------------------------------+-------------------------------------------+
| Category revenue vs margin (scatter,      | Category Pareto (column + cumulative %)   |
| size = units)                             |                                           |
+-------------------------------------------+-------------------------------------------+
```
Answers Q8.

## 3. Design standards

- Layout grid 1280 x 720, KPI cards top row, max 6 visuals per page plus slicers.
- Colour-blind-safe palette; red/green never the only signal (arrows and labels on variance).
- Currency BRL with 0 dp on axes, 2 dp on cards and tables; percentages 1 dp.
- Alt text on every visual; tab order set; minimum 12 pt.
- Performance: test every page with Performance Analyzer after deployment; target under 2 s per visual at
  full volume (design target, not measured).
