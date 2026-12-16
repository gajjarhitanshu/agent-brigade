"""Event store (Postgres) + publisher (Redis). Store first, publish after commit."""
import uuid

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Event, Run
from app.events.schema import EventOut, EventType


def channel(run_id: uuid.UUID) -> str:
    return f"run:{run_id}"


def _out(e: Event) -> EventOut:
    return EventOut(run_id=e.run_id, seq=e.seq, type=e.type, agent_id=e.agent_id,
                    task_id=e.task_id, payload=e.payload, ts=e.ts)


class EventBus:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], redis: Redis):
        self.sessions = sessions
        self.redis = redis

    async def emit(self, run_id: uuid.UUID, type: EventType, *, agent_id: str | None = None,
                   task_id: str | None = None, payload: dict | None = None) -> EventOut:
        async with self.sessions() as s, s.begin():
            # Lock the run row so concurrent emitters get strictly increasing seq.
            await s.execute(select(Run.id).where(Run.id == run_id).with_for_update())
            seq = (await s.execute(
                select(func.coalesce(func.max(Event.seq), 0) + 1).where(Event.run_id == run_id)
            )).scalar_one()
            row = Event(run_id=run_id, seq=seq, type=str(type), agent_id=agent_id,
                        task_id=task_id, payload=payload or {})
            s.add(row)
            await s.flush()
            await s.refresh(row)
            ev = _out(row)
        await self.redis.publish(channel(run_id), ev.model_dump_json())
        return ev

    async def list_after(self, run_id: uuid.UUID, after: int = 0) -> list[EventOut]:
        async with self.sessions() as s:
            rows = (await s.execute(
                select(Event).where(Event.run_id == run_id, Event.seq > after).order_by(Event.seq)
            )).scalars().all()
            return [_out(r) for r in rows]
