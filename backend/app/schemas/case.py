from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.surrogate.naca import parse_naca


class CaseCreate(BaseModel):
    airfoil: str = Field(examples=["NACA 2412"])
    aoa_deg: float = Field(ge=-90, le=90, description="Angle of attack, degrees")
    u_inf: float = Field(gt=0, le=340, description="Inflow speed, m/s (subsonic)")

    @field_validator("airfoil")
    @classmethod
    def normalise_airfoil(cls, value: str) -> str:
        return parse_naca(value).code  # raises ValueError -> 422 for unsupported shapes


class ResultOut(BaseModel):
    source: str
    cl: float
    cd: float
    l_over_d: float | None = None
    meta: dict
    create_time: datetime

    model_config = ConfigDict(from_attributes=True)


# the bulky parts of Job.progress, served only by GET /cases/{id}/convergence
PROGRESS_HISTORY_KEYS = ("residuals", "forces")


class JobOut(BaseModel):
    id: int
    kind: str
    status: str
    error: str | None
    attempts: int
    progress: dict | None = None  # stage, iteration, end, cap, elapsed_s, drift (no history)
    update_time: datetime

    @field_validator("progress")
    @classmethod
    def summary_only(cls, value: dict | None) -> dict | None:
        if not value:
            return value
        return {k: v for k, v in value.items() if k not in PROGRESS_HISTORY_KEYS}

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
