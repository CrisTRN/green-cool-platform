from datetime import datetime
from decimal import Decimal
from typing import Annotated, Optional
from uuid import UUID
from pydantic import Field
from .document_models import DocumentModel
from .document_models import ClockAction

class OfflineClock(ClockAction):
    occurred_at: datetime
    expected_key: Optional[UUID] = None

class GpsConsent(DocumentModel):
    consent: bool

class GpsPoint(DocumentModel):
    id: UUID
    recorded_at: datetime
    latitude: Annotated[Decimal,Field(ge=-90,le=90,decimal_places=6)]
    longitude: Annotated[Decimal,Field(ge=-180,le=180,decimal_places=6)]
    accuracy: Annotated[Decimal,Field(ge=0,le=100,decimal_places=2)]

class GpsBatch(DocumentModel):
    points: list[GpsPoint] = Field(min_length=1,max_length=100)
