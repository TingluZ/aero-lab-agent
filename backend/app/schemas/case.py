from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


# Bounds on a run's iteration cap. Below 1000 the stopping rule has little to compare; the top
# is about 45 minutes on a laptop, and a run still drifting there is not going to be steady.
MIN_ITERATIONS, MAX_ITERATIONS = 1000, 20_000


class VerifyIn(BaseModel):
    """Options for a solver run. None of them: a new run with the default cap."""

    max_iterations: int | None = Field(
        default=None, ge=MIN_ITERATIONS, le=MAX_ITERATIONS, description="Cap for a new run"
    )
    continue_by: int | None = Field(
        default=None, ge=100, le=10_000, description="Continue the unsettled run by this many"
    )

    @model_validator(mode="after")
    def one_option(self):
        if self.max_iterations is not None and self.continue_by is not None:
            raise ValueError("Give max_iterations (a new run) or continue_by, not both.")
        return self


# the bulky parts of Job.progress, served only by GET /cases/{id}/convergence
PROGRESS_HISTORY_KEYS = ("residuals", "forces")


class JobOut(BaseModel):
    id: int
    kind: str
    status: str
    error: str | None
    attempts: int
    max_iterations: int | None = None
    can_continue: bool = False  # stopped unsettled, and its solver state is still there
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
