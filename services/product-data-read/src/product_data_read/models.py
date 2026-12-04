"""The view rows: one Pydantic model per row schema in the contract (the C# app's openapi.json, components.schemas).

Each model reads a Marten document (PascalCase keys, as the C# app stores them) and writes the JSON of the C#
endpoint (camelCase keys). tests/test_openapi_match.py checks that every model has exactly the properties of its
OpenAPI schema, with the same required and nullable parts.

Times stay strings: the C# app writes an Instant as ISO-8601 in UTC with a Z (NodaTime ExtendedIso, up to nine
fraction digits) and a LocalDate as yyyy-MM-dd. Passing the stored string through keeps the answer equal to the C#
answer; a Python datetime would round to microseconds.

Each query slice adds the models of its views at the end of this file, under a line `# --- slice <SliceName> ---`
(the kit skill build-view-reader). A role's copy of a view subclasses the first model, so the fields stay the same.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: F401  (the models of the slices use it)

from pydantic import AliasChoices, AliasGenerator, BaseModel, ConfigDict, WithJsonSchema
from pydantic.alias_generators import to_camel, to_pascal

Instant = Annotated[str, WithJsonSchema({"type": "string", "format": "date-time"})]
LocalDate = Annotated[str, WithJsonSchema({"type": "string", "format": "date"})]


def _read_alias(name: str) -> AliasChoices:
    # Marten's document keys are PascalCase; camelCase is accepted too, so a test can build a row from a C# answer.
    return AliasChoices(to_pascal(name), to_camel(name), name)


class Row(BaseModel):
    model_config = ConfigDict(
        alias_generator=AliasGenerator(validation_alias=_read_alias, serialization_alias=to_camel),
        populate_by_name=True,
        frozen=True,
    )


# --- slice FindProductsToManage ---


class ProductsUnderManagementRow(Row):
    """list-view ProductsUnderManagement (slice FindProductsToManage): one row per productId."""

    product_id: UUID
    sku: str
    brand: str
    name: str
    lifecycle_state: str
    specified: bool
    review: str
    replacement_product_id: UUID | None = None
