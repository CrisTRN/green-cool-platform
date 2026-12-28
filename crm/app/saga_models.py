"""Date fiscale explicite pentru exportul DEV, fără emitere de facturi."""
from datetime import date
from typing import Optional, Annotated
from uuid import UUID
from pydantic import Field, StringConstraints, model_validator
from .document_models import DocumentModel

Text=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=150)]

class FiscalParty(DocumentModel):
    name: Text
    tax_id: Annotated[str,StringConstraints(strip_whitespace=True,pattern=r"^(RO)?[0-9]{2,12}$")]
    country: Annotated[str,StringConstraints(pattern=r"^[A-Z]{2}$")]
    county: Annotated[str,StringConstraints(pattern=r"^[A-Z]{1,2}$")]
    city: Text
    address: Text
    registry: str = Field(default="",max_length=60)

class SagaDraft(DocumentModel):
    quote_id: UUID
    reference: Annotated[str,StringConstraints(pattern=r"^DEV-[A-Za-z0-9_-]{1,40}$")]
    document_date: date
    due_date: date
    supplier: FiscalParty
    customer: FiscalParty
    reverse_charge: bool
    vat_on_receipt: bool
    unit: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=12)]
    @model_validator(mode="after")
    def valid(self):
        if self.due_date<self.document_date:
            raise ValueError("Scadență invalidă.")
        if self.supplier.tax_id.removeprefix("RO")==self.customer.tax_id.removeprefix("RO"):
            raise ValueError("Furnizorul și clientul trebuie să fie diferiți.")
        return self

class Simulation(DocumentModel):
    outcome: str = Field(pattern=r"^(success|failure|partial)$")

class Reconciliation(DocumentModel):
    external_id: Annotated[str,StringConstraints(pattern=r"^SIM-[A-Za-z0-9-]{1,60}$")]

class ArticleSelection(DocumentModel):
    product_ids: list[UUID] = Field(min_length=1,max_length=500)
    article_type: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=40)]
    vat: Annotated[__import__("decimal").Decimal,Field(ge=0,le=100,decimal_places=2)]
