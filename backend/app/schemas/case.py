from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.surrogate.naca import parse_naca4


class CaseCreate(BaseModel):
    airfoil: str = Field(examples=["NACA 2412"])
    aoa_deg: float = Field(ge=-90, le=90, description="Angle of attack, degrees")
    u_inf: float = Field(gt=0, le=340, description="Inflow speed, m/s (subsonic)")

    @field_validator("airfoil")
    @classmethod
    def normalise_airfoil(cls, value: str) -> str:
        return parse_naca4(value).code  # raises ValueError -> 422 for unsupported shapes


class ResultOut(BaseModel):
    source: str
    cl: float
    cd: float
    l_over_d: float | None = None
    meta: dict
    create_time: datetime

    model_config = ConfigDict(from_attributes=True)


class JobOut(BaseModel):
    id: int
    kind: str
    status: str
    error: str | None
    attempts: int

    model_config = ConfigDict(from_attributes=True)


class CaseOut(BaseModel):
    id: int
    study_id: int
    airfoil: str
    aoa_deg: float
    u_inf: float
    status: str
    trust: dict
    results: list[ResultOut]
    jobs: list[JobOut]

    model_config = ConfigDict(from_attributes=True)
