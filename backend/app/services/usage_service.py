"""Usage metering and the public demo's limits (decision 0023).

Every metered action is a row in usage_events. Limits are counted per UTC day (and per calendar
month for solver runs) from those rows, so they survive restarts and hold across instances.

Who counts as one guest: the guest account (a token kept in the browser) and, separately, a keyed
hash of the network address. Neither is reliable alone: a private window makes a new guest
account, and an office or campus shares one address. So the limit that protects the budget is the
daily pool for all guests together; the per-guest and per-address limits keep it fair.
"""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.exceptions import BusinessException
from app.config import settings
from app.models.case import Case, Job
from app.models.study import Study
from app.models.usage import UsageEvent
from app.models.user import User

# --- client address -----------------------------------------------------------------


def client_ip(request: Request) -> str | None:
    """The caller's address. Behind FORWARDED_HOPS proxies that each append the address they saw
    to X-Forwarded-For, the client is that many entries from the right; entries further left are
    whatever the client sent and can't be trusted."""
    if settings.FORWARDED_HOPS > 0:
        hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",")]
        hops = [h for h in hops if h]
        if len(hops) >= settings.FORWARDED_HOPS:
            return hops[-settings.FORWARDED_HOPS]
    return request.client.host if request.client else None


def hash_ip(ip: str | None, day: str | None = None) -> str | None:
    """Keyed hash of an address, salted with the UTC date: the same address gives the same value
    within a day (enough to count it) and a different one the next day, and without the server's
    key it can't be reversed by trying every address."""
    if not ip:
        return None
    day = day or datetime.now(UTC).strftime("%Y-%m-%d")
    key = hashlib.sha256(b"ip-hash:" + settings.JWT_SECRET_KEY.encode()).digest()
    return hmac.new(key, f"{day}|{ip}".encode(), hashlib.sha256).hexdigest()[:32]


def request_ip_hash(request: Request) -> str | None:
    return hash_ip(client_ip(request))


# --- counting -----------------------------------------------------------------


def _day_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _month_start() -> datetime:
    return _day_start().replace(day=1)


def count(db: Session, kind: str, since: datetime, **where) -> int:
    q = select(func.count(UsageEvent.id)).where(
        UsageEvent.kind == kind, UsageEvent.create_time >= since
    )
    for column, value in where.items():
        q = q.where(getattr(UsageEvent, column) == value)
    return db.scalar(q) or 0


def last_seen(db: Session, user_ids: list[int]) -> dict[int, datetime]:
    """Each user's latest metered action (guest start, message, prediction, solver run). Signing
    in and reading studies aren't metered, so this is the last time they used the demo."""
    if not user_ids:
        return {}
    rows = db.execute(
        select(UsageEvent.user_id, func.max(UsageEvent.create_time))
        .where(UsageEvent.user_id.in_(user_ids))
        .group_by(UsageEvent.user_id)
    ).all()
    # SQLite returns the moment without its zone
    return {uid: t if t.tzinfo else t.replace(tzinfo=UTC) for uid, t in rows}


def record(
    db: Session,
    user: User | None,
    kind: str,
    ip_hash: str | None = None,
    cost_usd: float | None = None,
    **meta,
) -> UsageEvent:
    event = UsageEvent(
        user_id=user.id if user else None,
        role=user.role if user else "guest",
        kind=kind,
        ip_hash=ip_hash,
        cost_usd=cost_usd,
        meta=meta,
    )
    db.add(event)
    db.commit()
    return event


# --- cost ---------------------------------------------------------------------------------


def llm_cost(input_tokens: int | None, output_tokens: int | None) -> float:
    return (
        (input_tokens or 0) * settings.COST_LLM_INPUT_PER_M
        + (output_tokens or 0) * settings.COST_LLM_OUTPUT_PER_M
    ) / 1e6


def compute_cost(seconds: float) -> float:
    return seconds * settings.COST_COMPUTE_PER_S


def month_cost(db: Session) -> float:
    q = select(func.coalesce(func.sum(UsageEvent.cost_usd), 0.0)).where(
        UsageEvent.create_time >= _month_start()
    )
    return float(db.scalar(q) or 0.0)


def check_budget(db: Session, user: User) -> None:
    """Raise once this month's estimated spend reaches MONTHLY_BUDGET_USD. Admins keep working
    (their use still counts), so the owner can look into it."""
    if user.role == "admin":
        return
    if month_cost(db) >= settings.MONTHLY_BUDGET_USD:
        raise BusinessException(
            message="The demo has used its budget for this month. It reopens on the 1st. "
            + _contact(),
            code=503,
        )


def _limit(message: str) -> BusinessException:
    return BusinessException(message=f"{message} {_contact()}", code=429)


def _contact() -> str:
    return f"For more, {settings.LIMIT_CONTACT}."


# --- checks -----------------------------------------------------------------


def check_chat(db: Session, user: User, ip_hash: str | None) -> None:
    """Raise if this user may not send another chat message today."""
    check_budget(db, user)
    if user.role == "admin":
        return
    today = _day_start()
    if user.role == "guest":
        if count(db, "chat", today, user_id=user.id) >= settings.GUEST_CHAT_PER_DAY:
            raise _limit(
                f"Guests can send {settings.GUEST_CHAT_PER_DAY} messages a day, and you've "
                "used them for today."
            )
        if ip_hash and count(db, "chat", today, ip_hash=ip_hash, role="guest") >= (
            settings.GUEST_CHAT_PER_IP_PER_DAY
        ):
            raise _limit("Guests on this network have used today's messages.")
        if count(db, "chat", today, role="guest") >= settings.GUEST_CHAT_POOL_PER_DAY:
            raise _limit(
                "The guest demo has reached today's message limit. It resets at 00:00 UTC."
            )
    elif count(db, "chat", today, user_id=user.id) >= settings.MEMBER_CHAT_PER_DAY:
        raise _limit(f"Accounts can send {settings.MEMBER_CHAT_PER_DAY} messages a day.")


def check_prediction(db: Session, user: User) -> None:
    """Raise if this user may not run another new surrogate prediction today (guests only)."""
    check_budget(db, user)
    if user.role != "guest":
        return
    if count(db, "prediction", _day_start(), user_id=user.id) >= (
        settings.GUEST_PREDICTIONS_PER_DAY
    ):
        raise _limit(
            f"Guests can run {settings.GUEST_PREDICTIONS_PER_DAY} new predictions a day, and "
            "you've used them for today."
        )


def openfoam_refusal(db: Session, user: User) -> str | None:
    """Why this user may not start an OpenFOAM run now, or None if they may."""
    if not settings.OPENFOAM_ENABLED:
        return "OpenFOAM runs aren't available on this deployment yet."
    if user.role == "guest":
        return f"OpenFOAM runs need an account. {_contact()}"
    if user.role != "admin" and month_cost(db) >= settings.MONTHLY_BUDGET_USD:
        return "The demo has used its budget for this month."
    if count(db, "openfoam", _month_start()) >= settings.OPENFOAM_PER_MONTH:
        return "The demo has used this month's OpenFOAM runs."
    if user.role == "admin":
        return None
    open_jobs = db.scalar(
        select(func.count(Job.id))
        .join(Case, Job.case_id == Case.id)
        .join(Study, Case.study_id == Study.id)
        .where(Study.owner_id == user.id, Job.status.in_(("queued", "running")))
    )
    if open_jobs:
        return "You already have an OpenFOAM run queued or running; one at a time."
    if count(db, "openfoam", _day_start(), user_id=user.id) >= settings.OPENFOAM_PER_USER_PER_DAY:
        return f"Accounts can start {settings.OPENFOAM_PER_USER_PER_DAY} OpenFOAM runs a day."
    return None


def check_openfoam(db: Session, user: User) -> None:
    if reason := openfoam_refusal(db, user):
        code = 403 if user.role == "guest" or not settings.OPENFOAM_ENABLED else 429
        raise BusinessException(message=reason, code=code)


def check_guest_signup(db: Session, ip_hash: str | None) -> None:
    if ip_hash and count(db, "guest", _day_start(), ip_hash=ip_hash) >= (
        settings.GUEST_SIGNUPS_PER_IP_PER_DAY
    ):
        raise _limit("Too many guest sessions from this network today.")


def summary(db: Session, user: User) -> dict:
    """What the UI shows: the user's role, what they may do, and today's counts against limits."""
    today = _day_start()
    chat_limit = {
        "guest": settings.GUEST_CHAT_PER_DAY,
        "user": settings.MEMBER_CHAT_PER_DAY,
    }.get(user.role)
    return {
        "role": user.role,
        "can_run_openfoam": settings.OPENFOAM_ENABLED and user.role != "guest",
        "openfoam_note": openfoam_refusal(db, user)
        if not settings.OPENFOAM_ENABLED or user.role == "guest"
        else None,
        "chat_used_today": count(db, "chat", today, user_id=user.id),
        "chat_limit_per_day": chat_limit,  # None = no limit (admin)
        "openfoam_used_today": count(db, "openfoam", today, user_id=user.id),
        "openfoam_limit_per_day": None
        if user.role == "admin"
        else (0 if user.role == "guest" else settings.OPENFOAM_PER_USER_PER_DAY),
        "contact": settings.LIMIT_CONTACT,
    }


def guest_cutoff() -> datetime:
    return datetime.now(UTC) - timedelta(days=settings.GUEST_RETENTION_DAYS)
