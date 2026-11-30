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
