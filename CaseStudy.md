# Case Study - Executive Retail Analytics Platform

*Neeraj Rawat - Senior Analytics Engineer (Microsoft Fabric, Power BI)*

> Reference implementation on the public Kaggle dataset
> `terencicp/e-commerce-dataset-by-olist-as-an-sqlite-database`, using a synthetic sample. The scenario
> and stakeholders are illustrative; no client, employer or real business result is implied.

## Situation

A marketplace retailer's leadership receives four different "revenue" numbers each month. Marketing counts
customers per order, finance has no product cost, logistics tracks delivery in spreadsheets, and category
managers rank products by units rather than value.

## Task

Design and build a governed analytics platform on Microsoft Fabric covering executive reporting, customer
analytics, supply-chain analytics and product analytics, with KPIs that every team accepts.

## Actions

1. **Requirements first.** Captured 9 business questions and 12 functional requirements with testable
   acceptance criteria ([BusinessRequirements.md](BusinessRequirements.md)).
2. **KPI framework.** One definition, formula, grain, owner and target placeholder per KPI; assumptions
   (no COGS, freight pass-through, purchase-date recognition) written down and parameterised
   ([KPIFramework.md](KPIFramework.md)).
3. **Grain decisions.** `dim_customer` at person level (`customer_unique_id`); separate order and order-item
   facts so delivery and payment metrics are never allocated to items.
4. **Quality by design.** A DQ register with three severities (quarantine / flag / fix) and a 1% pipeline gate;
   each injected defect in the sample is caught by its rule.
5. **Incremental and idempotent.** Snapshot-based bronze, hash-MERGE silver with soft deletes, and
   "update only if changed" star-schema upserts - a re-run writes zero rows.
6. **Executable proof.** The SQL layer runs on SQLite with 33 automated checks, including independent
   pandas recomputation of revenue, AOV, on-time % and repeat rate.
7. **Power BI.** Direct Lake model with 31 measures, cohort matrix via a disconnected offset table, RFM from a
   materialised `customer_value` table, and regional RLS.

## Results (what exists today)

- Runnable SQL layer validated on synthetic data: 33/33 checks pass; 2 quarantined items, 2 flagged payment
  mismatches, 1 delivery excluded from on-time KPIs, all as designed.
- Complete Fabric artifact set: 2 notebooks, pipeline JSON, 5 T-SQL scripts, TMDL model, 4-area report design.

Expected outcomes after deployment (targets to be agreed, not measured): one revenue number across teams,
segment-based marketing budgets, and a monthly logistics review driven by on-time % by state.

## Trade-offs I made

| Choice | Alternative | Reason |
|---|---|---|
| Assumed COGS ratio table | Omit profit | Leaders need a margin view; the assumption is explicit and replaceable |
| Heuristic predicted CLV | BG/NBD + Gamma-Gamma | Explainable for v1; statistical model is the next iteration |
| Fixed frequency bands in RFM | Frequency quintiles | Most customers buy once; quintiles would be arbitrary |
| Business logic in Warehouse T-SQL | All in Spark | SQL-first analysts, transactional multi-table loads |
| Materialised model tables | Model on views | Views force Direct Lake to DirectQuery fallback |

## Next steps

- Replace assumed cost ratios with real COGS or a commission model.
- Add the seller acquisition funnel (lead tables are already landed).
- Fit a probabilistic CLV model and compare with the heuristic.
- Deploy to a trial capacity with the full dataset and record load and query times.
