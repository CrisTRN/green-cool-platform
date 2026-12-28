"""Contracte pentru flotă, scule și pontaj."""
from datetime import date, datetime
from typing import Annotated, Literal, Optional
from uuid import UUID
from pydantic import Field, field_validator, model_validator

from .document_models import DocumentModel
from .inventory_models import Money, Quantity
from .models import Code


class Vehicle(DocumentModel):
    code: Code
    stock_location: Optional[Code] = None
    plate: Optional[str] = Field(default=None, max_length=30)
    vin: Optional[str] = Field(default=None, max_length=40)
    make: str = Field(default="", max_length=80)
    model: str = Field(default="", max_length=80)
    active: bool = True
    cost_per_km: Optional[Money] = None


class VehicleRecord(DocumentModel):
    kind: Literal["rca", "casco", "itp", "rovinieta", "fuel", "service", "repair", "tires", "document"]
    occurred_on: date
    expires_on: Optional[date] = None
    odometer: Optional[Quantity] = None
    quantity: Optional[Quantity] = None
    cost: Optional[Money] = None
    notes: str = Field(default="", max_length=2000)


class JourneyStart(DocumentModel):
    vehicle_code: Code
    odometer_start: Quantity
    departure: str = Field(default="", max_length=300)
    purpose: str = Field(default="", max_length=300)


class JourneyStop(DocumentModel):
    odometer_end: Quantity
    arrival: str = Field(default="", max_length=300)
    route: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=2000)
    jobs: set[UUID] = Field(default_factory=set)


class JourneyManual(JourneyStart, JourneyStop):
    driver_id: UUID
    starts_at: datetime
    ends_at: datetime

    @model_validator(mode="after")
    def valid(self):
        if self.starts_at.utcoffset() is None or self.ends_at.utcoffset() is None:
            raise ValueError("Intervalul necesită fus orar.")
        if self.ends_at <= self.starts_at or self.odometer_end < self.odometer_start:
            raise ValueError("Interval sau kilometraj invalid.")
        return self


class Tool(DocumentModel):
    inventory_code: Code
    serial: Optional[str] = Field(default=None, max_length=120)
    make: str = Field(default="", max_length=80)
    model: str = Field(default="", max_length=80)
    purchased_on: Optional[date] = None
    value: Optional[Money] = None
    warranty_until: Optional[date] = None
    location: str = Field(default="", max_length=120)
    condition: str = Field(default="", max_length=120)


class ToolEvent(DocumentModel):
    kind: Literal["assign", "return", "inspection", "calibration", "repair", "maintenance", "location"]
    user_id: Optional[UUID] = None
    vehicle_code: Optional[Code] = None
    location: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=1000)


class Employee(DocumentModel):
    hourly_cost: Optional[Money] = None
    skills: str = Field(default="", max_length=1000)
    teams: set[UUID] = Field(default_factory=set)


class Absence(DocumentModel):
    starts_at: datetime
    ends_at: datetime
    reason: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def valid(self):
        if self.starts_at.utcoffset() is None or self.ends_at.utcoffset() is None or self.ends_at <= self.starts_at:
            raise ValueError("Interval invalid.")
        return self


class Correction(Absence):
    pass


class VehicleAssignment(DocumentModel):
    vehicle_code: Optional[Code] = None
