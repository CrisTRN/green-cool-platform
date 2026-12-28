from datetime import date, datetime, timedelta
from typing import Annotated, Optional
from uuid import UUID
from zoneinfo import ZoneInfo
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

BUCHAREST = ZoneInfo('Europe/Bucharest')
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=7, max_length=24, pattern=r'^\+?[0-9 ()-]+$')]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')

class Booking(StrictModel):
    name: Name
    phone: Phone
    city: Name
    address: Address
    service_code: Code
    quantity: int = Field(default=1, ge=1, le=10)
    preferred_date: date
    notes: str = Field(default='', max_length=1000)
    email: Optional[str] = Field(default=None, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    capacity_btu: Optional[int] = Field(default=None, ge=1, le=1000000)
    brand_model: str = Field(default='', max_length=150)
    building_type: str = Field(default='', max_length=80)
    floor: str = Field(default='', max_length=30)
    outdoor_access: str = Field(default='', max_length=300)
    preferred_interval: str = Field(default='', max_length=80)
    privacy_acknowledged: bool = False

    @field_validator('preferred_date')
    @classmethod
    def future_date(cls, value):
        today = datetime.now(BUCHAREST).date()
        if value < today or value > today + timedelta(days=366):
            raise ValueError('Data trebuie să fie în următoarele 366 de zile.')
        return value

class Team(StrictModel):
    name: Name

class Confirmation(StrictModel):
    team_id: UUID
    starts_at: datetime

    @field_validator('starts_at')
    @classmethod
    def aware_future(cls, value):
        if value.utcoffset() is None:
            raise ValueError('Ora trebuie să includă fusul orar.')
        if value <= datetime.now(BUCHAREST):
            raise ValueError('Programarea trebuie să fie în viitor.')
        return value

class InternalBooking(Booking):
    customer_id: Optional[UUID] = None


class LocalSchedule(StrictModel):
    team_id: UUID
    starts_local: datetime

    def confirmation(self):
        from datetime import timezone
        local = self.starts_local
        if local.tzinfo is not None:
            raise ValueError("Introdu ora locală fără offset, în Europe/Bucharest.")
        candidates = []
        for fold in (0, 1):
            candidate = local.replace(tzinfo=BUCHAREST, fold=fold)
            back = candidate.astimezone(timezone.utc).astimezone(BUCHAREST)
            if back.replace(tzinfo=None) == local:
                candidates.append(candidate)
        if not candidates or len({c.utcoffset() for c in candidates}) > 1:
            raise ValueError("Ora nu este unică din cauza schimbării orei. Alege alt interval.")
        return Confirmation(team_id=self.team_id, starts_at=candidates[0])


class BookingSchedule(StrictModel):
    booking: InternalBooking
    schedule: LocalSchedule


def end_at(start: datetime, duration_minutes: int, quantity: int) -> datetime:
    from datetime import timezone
    return start.astimezone(timezone.utc) + timedelta(minutes=duration_minutes * quantity)
