# Semantic model (TMDL)

Hand-authored TMDL for a Direct Lake model over the Warehouse `dw` schema. Not deployed from this
repository; open in Tabular Editor or commit into a Fabric Git-integrated workspace (add `definition.pbism`).

```
definition/
|-- model.tmdl                 settings + table/role references
|-- expressions.tmdl           DatabaseQuery (placeholder endpoint and warehouse id)
|-- relationships.tmdl         9 many-to-one relationships
|-- tables/                    one file per table; 29 measures on Orders.tmdl, 2 on Payments.tmdl
`-- roles/Region Scope.tmdl    dynamic RLS by region
```
