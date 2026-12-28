"""Contracte pentru parteneri și mapări de documente."""
from datetime import date
from typing import Annotated, Literal, Optional
from uuid import UUID
from pydantic import Field, model_validator
from .document_models import DocumentModel
from .inventory_models import Money
from .models import Name, Code

Source = Literal["job_id", "customer", "address", "service", "team", "scheduled", "notes",
                 "partner", "order_reference"]


class Partner(DocumentModel):
    name: Name
    contact: str = Field(default="", max_length=500)
    payment_terms: str = Field(default="", max_length=1000)
    technical_terms: str = Field(default="", max_length=2000)


class Contract(DocumentModel):
    reference: Code
    starts_on: Optional[date] = None
    ends_on: Optional[date] = None
    notes: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def dates(self):
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("Interval de contract invalid.")
        return self


class PartnerRate(DocumentModel):
    service_code: Code
    rate: Money


class Commercial(DocumentModel):
    partner_id: UUID
    order_reference: str = Field(default="", max_length=120)


class Requirement(DocumentModel):
    kind: Literal["checklist", "photo", "document"]
    code: str = Field(min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9_-]+$")


class Mapping(DocumentModel):
    source: Source
    target: str = Field(default="", max_length=120)
    page: Optional[int] = Field(default=None, ge=0, le=99)
    x: Optional[float] = Field(default=None, ge=0, le=2000)
    y: Optional[float] = Field(default=None, ge=0, le=2000)
    size: float = Field(default=10, ge=6, le=24)


class TemplateMap(DocumentModel):
    file_id: UUID
    previous_id: Optional[UUID] = None
    code: str = Field(min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9_-]+$")
    name: Name
    mode: Literal["tokens", "form", "position"]
    mapping: list[Mapping] = Field(min_length=1)


class ExportSelection(DocumentModel):
    documents: list[UUID] = Field(default_factory=list)
    photos: list[UUID] = Field(default_factory=list)
    templates: list[UUID] = Field(default_factory=list)

class ExportKinds(DocumentModel):
    kinds: list[str] = Field(default_factory=list)

class GeneratePartner(DocumentModel):
    template_id: UUID
