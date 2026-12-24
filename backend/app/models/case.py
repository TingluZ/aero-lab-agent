"""One flow condition on one geometry, and everything computed for it.

Status moves: predicted -> (verifying -> verified | verify_failed). A case outside the
surrogate's training envelope is still predicted, but flagged, so the report can say so.
"""

from sqlalchemy import JSON, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Case(Base):
    __tablename__ = "cases"

    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id", ondelete="CASCADE"), index=True)
    airfoil: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g. "NACA 2412"
    aoa_deg: Mapped[float] = mapped_column(Float, nullable=False)
    u_inf: Mapped[float] = mapped_column(Float, nullable=False)  # inflow speed, m/s
    status: Mapped[str] = mapped_column(String(20), default="predicted")
    # Trust gate output (app/surrogate/trust.py): {"verdict": "trusted" | "doubtful" |
    # "out_of_envelope", "score": 0..1 | None, "in_envelope": bool, "reasons": [check, ...]}.
    # Rows from before the gate have only in_envelope and string reasons.
    trust: Mapped[dict] = mapped_column(JSON, default=dict)

    study: Mapped["Study"] = relationship(back_populates="cases")  # noqa: F821
    results: Mapped[list["Result"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", order_by="Result.id"
    )
    jobs: Mapped[list["Job"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", order_by="Job.id"
    )


class Result(Base):
    """A set of coefficients for a case. A case can have one per source, so the
    surrogate's answer and the solver's answer sit side by side and can be scored."""

    __tablename__ = "results"

    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(30))  # predictor name, or "openfoam"
    cl: Mapped[float] = mapped_column(Float)
    cd: Mapped[float] = mapped_column(Float)
    fields_path: Mapped[str | None] = mapped_column(String(255))  # field arrays live in files
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # timings, model version, ...

    case: Mapped["Case"] = relationship(back_populates="results")


class Job(Base):
    """A queued solver run. The worker claims the oldest queued job."""

    __tablename__ = "jobs"

    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30), default="openfoam")
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    # queued -> running -> done | failed
    error: Mapped[str | None] = mapped_column(String(500))
    attempts: Mapped[int] = mapped_column(default=0)
    # Live and final state of the run, written by the worker (app/cfd/monitor.py snapshot):
    # stage, iteration, residual and Cl/Cd histories. Kept after the run, so a failed run
    # still shows why it failed.
    progress: Mapped[dict | None] = mapped_column(JSON)
    # Iteration cap in total, counting those before a continue. None: OPENFOAM_ITERATIONS.
    max_iterations: Mapped[int | None] = mapped_column()
    # A run that hit its cap unsettled leaves its solver state on the worker's disk under this
    # name. Continuing hands it to the new job, which then resumes instead of starting over.
    saved_state: Mapped[str | None] = mapped_column(String(100))

    @property
    def can_continue(self) -> bool:
        return self.status == "failed" and self.saved_state is not None

    case: Mapped["Case"] = relationship(back_populates="jobs")
