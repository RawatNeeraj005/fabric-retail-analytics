# Architecture - Executive Retail Analytics Platform

Microsoft Fabric reference architecture. Portfolio build on a public dataset; Fabric items are described as
designed, not deployed. The SQL layer is executed locally on SQLite (see README).

## 1. Solution diagram

```mermaid
flowchart TB
    subgraph Source
        S[olist.sqlite snapshot<br/>9 operational + 2 marketing tables]
    end

    subgraph ADF[Data Factory - pl_retail_daily]
        C[Copy snapshot]
        N1[nb_10_bronze_olist]
        N2[nb_20_silver_olist]
        D1[dq.usp_register_issues]
        G{DQ gate<br/>quarantine > 1%?}
        L[etl.usp_load_all]
        R[Semantic model refresh]
        A[Teams alert]
    end

    subgraph LH[Lakehouse lh_retail]
        F[(Files/landing/olist/date)]
        B[(bronze_* - STRING,<br/>_snapshot_date partitions)]
        SV[(silver_* - typed,<br/>_row_hash, _is_deleted)]
    end

    subgraph WH[Warehouse wh_retail]
        STG[stg.* views]
        DQ[(dq.rule / dq.quarantine)]
        DW[(dw.dim_* / dw.fact_*)]
        CV[(dw.customer_value<br/>dw.dim_month_offset)]
        RPT[rpt.vw_* KPI views]
        SEC[sec.region_policy RLS]
    end

    subgraph PBI[Power BI]
        SM[Direct Lake semantic model<br/>31 measures, Region Scope role]
        REP[Executive / Customer /<br/>Supply Chain / Product]
    end

    S --> C --> F --> N1 --> B --> N2 --> SV
    SV --> STG --> D1 --> DQ --> G
    G -- no --> L --> DW --> RPT --> CV
    G -- yes --> A
    SEC -.-> DW
    DW --> SM
    CV --> SM
    L --> R --> SM --> REP
```

## 2. Layer responsibilities

| Layer | Item | Responsibility | Pattern |
|---|---|---|---|
| Landing | Lakehouse Files | Immutable snapshot files, replayable | Copy activity |
| Bronze | Lakehouse Delta | Raw rows as STRING, lineage | Append per snapshot, idempotent |
| Silver | Lakehouse Delta | Typed, current state per natural key | Delta MERGE with hash; soft delete on full-snapshot absence |
| Staging | Warehouse views | Cleaning, de-duplication, geolocation collapse | Views (no storage) |
| DQ | Warehouse tables | Rule register, quarantine, pipeline gate | Insert-if-not-exists |
| Star | Warehouse tables | Conformed dims, facts, KPI-ready columns | MERGE, update only changed rows, stable keys |
| Serving | Warehouse views + tables | KPI contract for SQL; materialised tables for Direct Lake | Views + transactional refresh |
| Semantic | Direct Lake model | Measures, relationships, RLS | Framing refresh after load |

### Why business logic in the Warehouse (and not notebooks)

- The team's analysts are SQL-first; T-SQL procedures are reviewable and testable (mirrored in SQLite here).
- Warehouse transactions give consistent multi-table loads (dims + facts in one run).
- Spark is kept for what it does best: file ingestion, typing and Delta MERGE at volume.

## 3. Environments and CI/CD

| Stage | Workspace | Promotion |
|---|---|---|
| DEV | `ws_retail_dev` (Git-connected, feature branches) | PR to `main` |
| TEST | `ws_retail_test` | Fabric deployment pipeline, connection rules |
| PROD | `ws_retail_prod` | Approval gate |

CI on every PR: `python tests/validate.py` (SQL layer + KPI checks), JSON validation of the pipeline
definition, TMDL formatting check (Tabular Editor CLI, planned). Secrets: workspace identity and managed
connections only; nothing in code.

## 4. Security and privacy

| Control | Implementation |
|---|---|
| Workspace roles | Entra ID groups: platform admins, engineers (Contributor), report consumers via app audiences |
| Row-level security | Model role `Region Scope` (Customer[region] by UPN). SQL policy `sec.region_policy` for SQL users |
| Column-level security | Deny `est_cogs`, `gross_profit` to marketing in SQL; model uses object-level security if required |
| Personal data | Dataset holds no names/contacts; customer location limited to zip prefix and city; review text not modelled |
| Licence | CC BY-NC 4.0 per Kaggle metadata - non-commercial |

## 5. Performance notes

- **Bronze partitioned by `_snapshot_date`** (one partition per daily snapshot) - cheap snapshot pruning.
- **Silver MERGE** touches only rows whose `_row_hash` changed; OPTIMIZE after load on the three large tables.
- **Warehouse**: NOT ENFORCED primary keys give the optimizer join hints; statistics auto-maintained; KPI
  views aggregate from facts, the model reads tables.
- **Direct Lake**: all model tables are physical Warehouse tables (no views) to avoid DirectQuery fallback;
  no calculated columns; keys hidden; `customer_value` pre-computes RFM/CLV so DAX does not iterate persons.
- **DAX**: `Repeat Customer Rate %` iterates `VALUES(Orders[customer_key])` - acceptable at about 100k
  persons; if slow, read `Customer Value[frequency]` instead.
- **Two facts at different grains** (order vs item) avoid allocating order-level delivery/payment metrics to
  items, which would double count.
