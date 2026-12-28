"""Contracte pentru registrul echipamentelor și mentenanță."""
from datetime import date
from typing import Literal, Optional
from uuid import UUID
from pydantic import Field, model_validator
from .document_models import DocumentModel
from .inventory_models import Money
from .models import Code

class Equipment(DocumentModel):
    customer_id: UUID
    address_id: UUID
    kind: str = Field(min_length=1,max_length=80)
    manufacturer: str = Field(default="",max_length=100)
    model: str = Field(default="",max_length=100)
    capacity: str = Field(default="",max_length=80)
    indoor_serial: Optional[str] = Field(default=None,max_length=100)
    outdoor_serial: Optional[str] = Field(default=None,max_length=100)
    installed_on: Optional[date] = None
    technician_id: Optional[UUID] = None
    supplier_id: Optional[UUID] = None

class Warranty(DocumentModel):
    equipment_id: Optional[UUID] = None
    job_id: Optional[UUID] = None
    kind: Literal["equipment","installation","supplier"]
    starts_on: date
    ends_on: date
    conditions: str = Field(min_length=1,max_length=4000)
    @model_validator(mode="after")
    def valid(self):
        if not (self.equipment_id or self.job_id) or self.ends_on<self.starts_on:
            raise ValueError("Garanție invalidă.")
        return self

class Claim(DocumentModel):
    job_id: Optional[UUID] = None
    notes: str = Field(min_length=1,max_length=2000)

class ServiceContract(DocumentModel):
    customer_id: UUID
    reference: Code
    starts_on: date
    ends_on: date
    terms: str = Field(min_length=1,max_length=4000)
    @model_validator(mode="after")
    def valid(self):
        if self.ends_on<self.starts_on:
            raise ValueError("Interval invalid.")
        return self

class MaintenancePlan(DocumentModel):
    equipment_id: UUID
    service_code: Code
    interval_days: int = Field(ge=1,le=3650)
    next_due: date
    rate: Optional[Money] = None

class DirectCost(DocumentModel):
    kind: Literal["subcontract","other","transport"]
    amount: Money
    reason: str = Field(min_length=1,max_length=500)
