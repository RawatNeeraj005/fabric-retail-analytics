/* =============================================================================
   04_security_rls.sql - Fabric Warehouse wh_retail (T-SQL)
   Regional RLS for SQL consumers: regional managers see orders of customers in
   their region(s). Executives (role 'retail_exec') see all.
   Power BI uses the equivalent semantic-model role ('Region Scope') because
   SQL-endpoint RLS forces Direct Lake to fall back to DirectQuery.
   STATUS: reference T-SQL, not executed.
   ============================================================================= */

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'sec') EXEC('CREATE SCHEMA sec');
GO
IF OBJECT_ID('sec.user_region') IS NULL
CREATE TABLE sec.user_region (user_principal_name VARCHAR(256) NOT NULL, region VARCHAR(20) NOT NULL);
GO

CREATE OR ALTER FUNCTION sec.fn_region_predicate (@customer_key INT)
RETURNS TABLE
WITH SCHEMABINDING
AS
RETURN
    SELECT 1 AS allowed
    WHERE IS_ROLEMEMBER('retail_exec') = 1
       OR EXISTS (SELECT 1
                  FROM dw.dim_customer c
                  JOIN sec.user_region u ON u.region = c.region
                  WHERE c.customer_key = @customer_key
                    AND u.user_principal_name = USER_NAME());
GO

IF EXISTS (SELECT 1 FROM sys.security_policies WHERE name = 'region_policy')
    DROP SECURITY POLICY sec.region_policy;
GO
CREATE SECURITY POLICY sec.region_policy
    ADD FILTER PREDICATE sec.fn_region_predicate(customer_key) ON dw.fact_order,
    ADD FILTER PREDICATE sec.fn_region_predicate(customer_key) ON dw.fact_order_item
    WITH (STATE = ON);
GO

-- Column-level security: gross profit and cost are finance-only
-- DENY SELECT ON dw.fact_order_item (est_cogs, gross_profit) TO [retail_marketing];
