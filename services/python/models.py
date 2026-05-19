from enum import Enum

from pydantic import BaseModel


class Band(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class Address(BaseModel):
    house_number: str | None = None
    street: str | None = None
    unit: str | None = None
    city: str | None = None
    state: str | None = None
    zip: str | None = None


class FieldMatches(BaseModel):
    house_number: bool
    street: bool
    unit: bool
    city: bool
    state: bool
    zip: bool


class CandidateScore(BaseModel):
    candidate: str
    score: float
    band: Band
    field_matches: FieldMatches


class MatchRequest(BaseModel):
    query: str
    candidates: list[str]


class MatchResponse(BaseModel):
    best_match: str
    best_score: float
    best_band: Band
    all_scores: list[CandidateScore]
