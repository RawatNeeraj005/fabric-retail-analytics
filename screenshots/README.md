# Screenshots

No screenshots are included: Power BI and Fabric cannot be rendered from this repository. After deploying
(README > Implementation Guide), capture these images with these exact names. Page wireframes are in
[../DashboardDesign.md](../DashboardDesign.md).

| # | File name | What to capture |
|---|---|---|
| 1 | `01_workspace.png` | Workspace items: lh_retail, wh_retail, notebooks, pl_retail_daily, semantic model, report |
| 2 | `02_pipeline_run.png` | Successful `pl_retail_daily` run including the DQ gate branch |
| 3 | `03_dq_quarantine.png` | `SELECT rule_id, severity, COUNT(*) FROM dq.quarantine GROUP BY ...` result |
| 4 | `04_model_diagram.png` | Semantic model diagram (two facts, shared Customer/Date, disconnected Cohort Offset) |
| 5 | `05_executive.png` | Executive Overview page |
| 6 | `06_customer_cohort.png` | Customer page with cohort retention matrix and RFM treemap |
| 7 | `07_supply_chain.png` | Supply Chain page |
| 8 | `08_product.png` | Product page with Top 10 table and Pareto |
| 9 | `09_rls.png` | "View as role: Region Scope" for one region |
| 10 | `10_validate_run.png` | Terminal output of `python tests/validate.py` (33/33 passed) |

Use synthetic or public data only; hide tenant names, user names and workspace IDs.

## Dashboard mockups (rendered design mockups, not screenshots)

These PNGs are design mockups, not Power BI screenshots. They follow the page layouts in the dashboard design doc and every number on them is computed from the synthetic sample by `screenshots/mockups/generate_mockups.py`, which runs the SQLite SQL layer in `src/sql/sqlite/01..04` (the files `tests/validate.py` runs), executed on an in-memory copy of `data/sample/olist_sample.sqlite`. The canvas is deliberately neutral (no product UI, logos or fonts) and each image carries a "Design mockup - synthetic sample data" footer. Charts follow a shared standard: one value axis per chart, so dual-axis visuals in the design doc are drawn as stacked single-axis panels, and pie tiles as segmented bars. The real screenshots listed above are still to be captured; the mockups do not replace them.

```bash
pip install -r requirements.txt matplotlib
python screenshots/mockups/generate_mockups.py   # writes screenshots/mockups/*.png (3200 x 1800, 16:9)
```

**Executive Overview**

![Executive Overview - design mockup](mockups/pbi_mock_01_executive.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Customer Analytics - cohort retention and RFM**

![Customer Analytics - cohort retention and RFM - design mockup](mockups/pbi_mock_02_customer_cohort_rfm.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Supply Chain - delivery performance**

![Supply Chain - delivery performance - design mockup](mockups/pbi_mock_03_supply_chain.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

**Product Analytics**

![Product Analytics - design mockup](mockups/pbi_mock_04_product.png)

*Design mockup rendered from synthetic sample data; real screenshots to be added after building in Power BI.*

## Wireframe - cohort retention matrix (layout only; values are placeholders, not computed)

```
cohort   size   M0     M1     M2     M3     M4  ...  M12
2017-01   12   100%    8%     -      8%     -         -
2017-02   15   100%    -      7%     -      -         -
2017-03   11   100%    9%     9%     -      -         -
...
(blank = no activity; cohorts younger than N months show blank, not 0)
```

## Wireframe - Executive Overview

```
+------------+------------+------------+-------------+------------+------------------+
| Revenue    | Gross      | Gross      | Orders      | AOV        | Customers        |
| YoY %      | Profit*    | Margin %*  | MoM %       |            |                  |
+------------+------------+------------+-------------+------------+------------------+
| Revenue and Gross Profit* by month (column + line)                                 |
+------------------------------------------+-----------------------------------------+
| Revenue by state                         | Orders vs AOV by month                  |
+------------------------------------------+-----------------------------------------+
  * estimated
```
