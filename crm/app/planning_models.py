from datetime import datetime
from typing import Annotated, Optional
from uuid import UUID
from pydantic import Field, model_validator
from .document_models import DocumentModel

class RouteJob(DocumentModel):
    job_id: UUID
    required_skill: Optional[str] = Field(default=None,max_length=80)
    earliest: datetime
    latest: datetime
    @model_validator(mode="after")
    def valid(self):
        if self.earliest.utcoffset() is None or self.latest.utcoffset() is None or self.latest<=self.earliest:
            raise ValueError("Fereastră invalidă.")
        return self

class RouteTeam(DocumentModel):
    team_id: UUID
    starts_at: datetime
    ends_at: datetime
    @model_validator(mode="after")
    def valid(self):
        if self.starts_at.utcoffset() is None or self.ends_at.utcoffset() is None or self.ends_at<=self.starts_at:
            raise ValueError("Interval invalid.")
        return self

class RouteRequest(DocumentModel):
    jobs: list[RouteJob] = Field(min_length=1,max_length=50)
    teams: list[RouteTeam] = Field(min_length=1,max_length=20)
    # Chei de forma origin:<team UUID> și <job UUID>.
    minutes: dict[str, Annotated[int,Field(ge=0,le=1440)]] = Field(max_length=4000)
    @model_validator(mode="after")
    def unique(self):
        if len({j.job_id for j in self.jobs})!=len(self.jobs) or len({t.team_id for t in self.teams})!=len(self.teams):
            raise ValueError("Referințe duplicate.")
        return self
