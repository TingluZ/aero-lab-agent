"""The admin cost report: estimated spend for one month, from usage_events (decision 0025).

Rows of one month are few (a demo), so they are grouped in Python, which also keeps the date
handling the same on SQLite and PostgreSQL.
"""

from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.exceptions import BusinessException
from app.config import settings
from app.models.usage import UsageEvent
from app.models.user import User


def _month_bounds(month: str | None) -> tuple[datetime, datetime, str]:
    now = datetime.now(UTC)
    try:
        start = (
            datetime.strptime(month, "%Y-%m").replace(tzinfo=UTC)
            if month
            else now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        )
    except ValueError as exc:
        raise BusinessException(message="month must look like 2026-12.", code=422) from exc
    end = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    return start, end, start.strftime("%Y-%m")


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)  # SQLite drops the zone


def report(db: Session, month: str | None = None) -> dict:
    start, end, label = _month_bounds(month)
    events = db.scalars(
        select(UsageEvent).where(UsageEvent.create_time >= start, UsageEvent.create_time < end)
    ).all()
    names = {u.id: u.username for u in db.scalars(select(User))}

    def cost(e: UsageEvent) -> float:
        return e.cost_usd or 0.0

    by_kind: dict[str, dict] = defaultdict(lambda: {"count": 0, "cost_usd": 0.0})
    by_day: dict[str, dict] = defaultdict(lambda: {"cost_usd": 0.0, "chat": 0, "guests": set()})
    by_user: dict[str, dict] = {}
    guests: set[int] = set()
    for e in events:
        by_kind[e.kind]["count"] += 1
        by_kind[e.kind]["cost_usd"] += cost(e)
        day = by_day[_utc(e.create_time).strftime("%Y-%m-%d")]
        day["cost_usd"] += cost(e)
        day["chat"] += e.kind == "chat"
        if e.role == "guest":
            # one row per guest account; one visitor can be several (a private window, another
            # device), and the network column shows guests that came from the same address
            if e.user_id in names:  # SQLite keeps the id of a deleted account; PostgreSQL nulls it
                guests.add(e.user_id)
                day["guests"].add(e.user_id)
                key, label_ = f"user:{e.user_id}", f"Guest {e.user_id}"
            else:  # the account was purged after GUEST_RETENTION_DAYS
                key, label_ = "guests", "Deleted guests"
        else:
            key = f"user:{e.user_id}"
            label_ = names.get(e.user_id, "deleted account")
        row = by_user.setdefault(
            key,
            {
                "name": label_,
                "role": e.role,
                "chat": 0,
                "predictions": 0,
                "openfoam": 0,
                "cost_usd": 0.0,
                "networks": set(),
                "first_seen": None,
                "last_seen": None,
            },
        )
        row["cost_usd"] += cost(e)
        # first and last metered action this month (start, message, prediction, run), not page views
        moment = _utc(e.create_time)
        if row["first_seen"] is None or moment < row["first_seen"]:
            row["first_seen"] = moment
        if row["last_seen"] is None or moment > row["last_seen"]:
            row["last_seen"] = moment
        if e.ip_hash:
            row["networks"].add(e.ip_hash[:6])
        if e.kind in ("chat", "openfoam"):
            row[e.kind] += 1
        elif e.kind == "prediction":
            row["predictions"] += 1

    total = sum(cost(e) for e in events)
    return {
        "month": label,
        "budget_usd": settings.MONTHLY_BUDGET_USD,
        "total_usd": round(total, 4),
        "budget_used": round(total / settings.MONTHLY_BUDGET_USD, 4)
        if settings.MONTHLY_BUDGET_USD
        else None,
        "guest_accounts": len(guests),
        "by_kind": [
            {"kind": k, "count": v["count"], "cost_usd": round(v["cost_usd"], 4)}
            for k, v in sorted(by_kind.items())
        ],
        "by_day": [
            {
                "day": d,
                "cost_usd": round(v["cost_usd"], 4),
                "chat": v["chat"],
                "guest_accounts": len(v["guests"]),
            }
            for d, v in sorted(by_day.items())
        ],
        "by_user": sorted(
            (
                {
                    **v,
                    "cost_usd": round(v["cost_usd"], 4),
                    "networks": sorted(v["networks"]),
                    "first_seen": v["first_seen"].isoformat(),
                    "last_seen": v["last_seen"].isoformat(),
                }
                for v in by_user.values()
            ),
            key=lambda r: -r["cost_usd"],
        ),
        "rates": {
            "llm_input_per_m": settings.COST_LLM_INPUT_PER_M,
            "llm_output_per_m": settings.COST_LLM_OUTPUT_PER_M,
            "compute_per_s": settings.COST_COMPUTE_PER_S,
            "openfoam_run": settings.COST_OPENFOAM_RUN_USD,
        },
    }
