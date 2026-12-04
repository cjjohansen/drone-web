# Drone Web Product Data: read side (Python)

A read side in Python: FastAPI routes over the view documents (`mt_doc_*`) of a C# app that the Kairos factory
generated. It answers the same GET routes, with the same JSON, as the C# app's query endpoints. It never writes.

The python-fastapi kit of the event-model-factory made this folder (`kits/python-fastapi`, ADR-0163). The kit's
templates wrote the files that do not depend on a slice; an agent writes one query slice at a time with the kit's
skill `build-view-reader`. The rules are the kit's `rules.md`.

| path | what it is |
| --- | --- |
| `src/product_data_read/app.py` | `create_app()`: settings, the store, one router per query slice; Uvicorn calls it in factory mode |
| `src/product_data_read/slices/` | one file per query slice, `<slice_snake>.py`; the package finds them by name |
| `src/product_data_read/models.py` | one Pydantic model per row schema of the contract; each slice adds its models at the end |
| `src/product_data_read/store.py` | reads `mt_doc_*` with SQLAlchemy Core in read-only transactions; the only file that knows SQL |
| `src/product_data_read/roles.py` | the roles of the model's actors and the demo person of each role |
| `src/product_data_read/auth.py`, `settings.py`, `problems.py`, `filters.py` | sign-in, settings, problem details, uuid filters |
| `src/product_data_read/openapi_docs.py`, `dev_signin.py`, `user_jwts.py` | the /docs page, the Development sign-in panel and `POST /dev/token` |
| `tests/test_<slice_snake>.py` | one file per query slice, on the fake store of `tests/conftest.py` |
| `tests/test_openapi_match.py` | this app's OpenAPI against the contract `contract/openapi.json` |
| `tests/test_contract_csharp.py` | marker `contract`: Postgres in a container and the C# app; the same JSON on every route |
| `kit.params.json` | the kit parameters this folder was made with |

## Run it

You need Python 3.12 and [uv](https://docs.astral.sh/uv/). From this folder:

```bash
uv sync                                                    # once
uv run pytest tests/test_<slice_snake>.py tests/test_openapi_match.py -m "not contract and not whole_app"   # slice gate
uv run pytest                                              # app gate, part 1: every unit test and the whole OpenAPI match
uv run pytest -m contract -s                               # app gate, part 2: the contract test (container engine and .NET SDK)
uv run uvicorn product_data_read.app:create_app --factory --port <port>   # against a running C# app's database
```

Exit codes: 0 pass, 1 fail, 2 cannot run (the contract test with no container engine or no .NET SDK).

## What is left out

- OIDC tokens and the C# app's API key fallback: only HS256 tokens and the development headers sign in.
- The text of a 400: the status and the problem-details shape match the C# app; the `detail` text is this app's own.
- Live views (SignalR) and the `Kairos-Position` header.
- Commands: they stay in the C# app.
