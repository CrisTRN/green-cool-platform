"""Contracte pentru devize și documente interne de lucru."""
from decimal import Decimal
from typing import Annotated, Literal, Optional
from uuid import UUID
from datetime import date

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .inventory_models import Money

Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]
Point = tuple[Annotated[float, Field(ge=0, le=1)], Annotated[float, Field(ge=0, le=1)]]


class DocumentModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuoteLine(DocumentModel):
    description: str = Field(min_length=1, max_length=250)
    quantity: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=3)]
    unit_price: Money
    vat: Percent
    discount: Percent = Decimal(0)
    unit_cost: Optional[Money] = None


class QuoteCreate(DocumentModel):
    job_id: UUID
    kind: Literal["offer", "estimate", "final", "internal"]
    previous_id: Optional[UUID] = None
    valid_until: Optional[date] = None
    notes: str = Field(default="", max_length=2000)
    lines: list[QuoteLine] = Field(min_length=1)

    @model_validator(mode="after")
    def internal_costs(self):
        if self.kind != "internal" and any(l.unit_cost is not None for l in self.lines):
            raise ValueError("Costurile interne se păstrează în devizul intern.")
        return self


class Acceptance(DocumentModel):
    signature: Optional[Annotated[list[Annotated[list[Point], Field(min_length=2, max_length=200)]],
                                  Field(min_length=1, max_length=10)]] = None


class GenerateDocument(DocumentModel):
    job_id: UUID
    kind: Literal["work_order", "installation", "reception", "commissioning", "intervention",
                  "service", "cleaning", "warranty"]


class QuoteTemplate(DocumentModel):
    name: str = Field(min_length=2, max_length=120)
    kind: Literal["offer", "estimate", "final", "internal"]
    lines: list[QuoteLine] = Field(min_length=1)

    @model_validator(mode="after")
    def internal_costs(self):
        if self.kind != "internal" and any(l.unit_cost is not None for l in self.lines):
            raise ValueError("Costurile interne se păstrează în șablonul intern.")
        return self


class Prefix(DocumentModel):
    prefix: str = Field(min_length=2, max_length=16, pattern=r"^[A-Z0-9-]+$")


class ClockAction(DocumentModel):
    request_key: UUID
    action: Literal["travel", "arrive", "start", "pause", "resume", "stop"]


class JobSignature(Acceptance):
    kind: Literal["client", "technician"]
    signature: Annotated[list[Annotated[list[Point], Field(min_length=2, max_length=200)]],
                         Field(min_length=1, max_length=10)]
