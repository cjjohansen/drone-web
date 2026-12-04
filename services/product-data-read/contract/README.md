# Contract: the served OpenAPI of the C# app

`openapi.json` is the OpenAPI document that the C# app serves. The Kairos factory generates that app from the
catalog event model, `design/catalog-management-v2/eventmodel/product-lifecycle.kairos.yml`. The read side in this
folder must answer the same GET routes with the same JSON (the kit rule 7; `tests/test_openapi_match.py`).

drone-web does not hold the C# app. This file was made from event-model-factory at commit `b7148bbb`, with the model
of drone-web at commit `1cb7105`:

```bash
# in an event-model-factory checkout (npm install in dsl/kairos/tools first)
cd factory
dotnet run --project Galaxitech.Factory -- generate <drone-web>/design/catalog-management-v2/eventmodel/product-lifecycle.kairos.yml --out <app>
cd <app>
dotnet run --project src/ProductLifecycle.csproj -- openapi --output <drone-web>/services/product-data-read/contract/openapi.json
```

The document has both contexts of the model: ProductData (`/product-data/...`) and CatalogGovernance
(`/catalog-governance/...`). This read side serves ProductData only.

The contract test (`uv run pytest -m contract`) needs that C# app at `../product-lifecycle-app` (kit parameter
`csharpApp`). It is not in the repository; copy the generated app there to run the test, and do not commit it.
