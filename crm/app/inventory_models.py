"""Contracte pentru inventar și achiziții."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Name, Code

Quantity = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=3)]
Money = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2)]


class InventoryModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Location(InventoryModel):
    code: Code
    name: Name


class ProductUpdate(InventoryModel):
    name: Name
    category: str = Field(default="", max_length=120)
    unit: Code
    barcode: Optional[str] = Field(default=None, min_length=1, max_length=80)
    minimum: Quantity = Decimal(0)
    sale_price: Optional[Money] = None
    vat: Optional[Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]] = None
    active: bool = True


class Product(ProductUpdate):
    sku: Code
    serialized: bool = False


class Movement(InventoryModel):
    request_key: UUID
    kind: Literal["receive", "transfer", "reserve", "release", "consume", "return",
                  "adjust_in", "adjust_out", "count", "supplier_return"]
    product_id: UUID
    location: Code
    destination: Optional[Code] = None
    quantity: Quantity
    job_id: Optional[UUID] = None
    serial: Optional[str] = Field(default=None, min_length=1, max_length=120)
    purchase_line_id: Optional[UUID] = None
    unit_cost: Optional[Money] = None
    reason: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def positive_quantity(self):
        if self.kind != "count" and self.quantity <= 0:
            raise ValueError("Cantitatea trebuie să fie pozitivă.")
        return self


class Supplier(InventoryModel):
    name: Name
    contact: str = Field(default="", max_length=500)
    terms: str = Field(default="", max_length=1000)


class PurchaseLine(InventoryModel):
    product_id: UUID
    quantity: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=3)]
    unit_cost: Optional[Money] = None


class PurchaseOrder(InventoryModel):
    supplier_id: UUID
    reference: Code
    expected_date: Optional[date] = None
    lines: list[PurchaseLine] = Field(min_length=1)


class CsvImport(InventoryModel):
    csv: str = Field(min_length=1, max_length=15000)

class SupplierProduct(InventoryModel):
    product_id: UUID
    supplier_code: str = Field(default="", max_length=80)
