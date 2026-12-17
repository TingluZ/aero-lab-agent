# Import every model so Base.metadata knows all tables (used by Alembic).
from app.models.case import Case, Job, Result
from app.models.study import Study
from app.models.user import User

__all__ = ["Case", "Job", "Result", "Study", "User"]
