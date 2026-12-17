"""Per-instance owner limits: a daily token budget, a daily order count, and the queue position of waiting orders.
Days are UTC. A single order can overshoot the daily budget by at most the per-run cap (run_token_cap)."""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.db.models import Run

OCCUPYING = ("running", "approved")       # statuses that hold a worker slot (approved = its resume job is queued or running)


def day_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


@dataclass
class Usage:
    day: str
    tokens_used: int
    token_budget: int
    orders_today: int
    order_limit: int
    running: int
    queued: int
    max_concurrent: int
    resets_in_seconds: int

    def refusal(self) -> str | None:
        """None if a new order may start, otherwise a human-readable reason."""
        wait = f"It resets at 00:00 UTC (in {self.resets_in_seconds // 3600} h {self.resets_in_seconds % 3600 // 60} min)."
        if self.orders_today >= self.order_limit:
            return f"Daily order limit reached ({self.orders_today} of {self.order_limit}). {wait}"
        if self.tokens_used >= self.token_budget:
            return f"Daily token budget used up ({self.tokens_used:,} of {self.token_budget:,}). {wait}"
        return None


async def get_usage(sessions, *, now: datetime | None = None, token_budget: int, order_limit: int, max_concurrent: int) -> Usage:
    now = now or datetime.now(UTC)
    start, end = day_bounds(now)
    async with sessions() as s:
        orders, tokens = (await s.execute(
            select(func.count(Run.id), func.coalesce(func.sum(Run.tokens_used), 0)).where(Run.created_at >= start, Run.created_at < end)
        )).one()
        running = (await s.execute(select(func.count(Run.id)).where(Run.status.in_(OCCUPYING)))).scalar_one()
        queued = (await s.execute(select(func.count(Run.id)).where(Run.status == "queued"))).scalar_one()
    return Usage(day=start.date().isoformat(), tokens_used=int(tokens), token_budget=token_budget, orders_today=int(orders),
                 order_limit=order_limit, running=int(running), queued=int(queued), max_concurrent=max_concurrent,
                 resets_in_seconds=int((end - now).total_seconds()))


async def queue_ahead(sessions, run, max_concurrent: int) -> int:
    """How many orders must finish before this queued one can start (0 = starting now)."""
    if run.status != "queued":
        return 0
    async with sessions() as s:
        occupying = (await s.execute(select(func.count(Run.id)).where(Run.status.in_(OCCUPYING)))).scalar_one()
        earlier = (await s.execute(select(func.count(Run.id)).where(Run.status == "queued", Run.created_at < run.created_at))).scalar_one()
    return max(0, occupying + earlier - max_concurrent + 1)
