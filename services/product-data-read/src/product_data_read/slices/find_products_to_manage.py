"""Query slice FindProductsToManage (context ProductData): the manager's product list (screen ProductAdminList,
actor ProductLifecycleManager). View ProductsUnderManagement.
Model: design/catalog-management-v2/eventmodel/product-lifecycle.kairos.yml, slices.FindProductsToManage.
C#: src/ProductData/FindProductsToManage/FindProductsToManage.cs of the app the factory generates from that model.

The C# endpoint asks for no sign-in: the model gives its actors no role, so the contract has no security scheme and
no 401 or 403 answer. This route does the same (the contract wins over the kit's habit of one role per router).
"""

from __future__ import annotations

from fastapi import APIRouter

from ..models import ProductsUnderManagementRow
from ..store import View
from ._common import LIST_ERRORS, Store, filters, uuid_query

PRODUCTS_UNDER_MANAGEMENT = View("ProductsUnderManagementRow", "ProductId")

router = APIRouter(tags=["ProductData"])


@router.get("/product-data/products-under-management", operation_id="ProductsUnderManagement",
            response_model=list[ProductsUnderManagementRow], responses={400: LIST_ERRORS[400]},
            summary="The manager's product list.")
def products_under_management(store: Store, product_id: str | None = uuid_query("productId"),
                              replacement_product_id: str | None = uuid_query("replacementProductId")):
    rows = store.list(PRODUCTS_UNDER_MANAGEMENT, filters(ProductId=("productId", product_id),
                                                         ReplacementProductId=("replacementProductId",
                                                                               replacement_product_id)))
    return [ProductsUnderManagementRow.model_validate(r) for r in rows]
