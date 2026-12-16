import uuid
from collections.abc import AsyncIterator

from app.events.bus import EventBus, channel
from app.events.schema import EventOut


async def stream_events(bus: EventBus, run_id: uuid.UUID, after: int = 0,
                        keepalive: float = 15.0) -> AsyncIterator[EventOut | None]:
    """Replay stored events after `after`, then live ones. Yields None as a keepalive tick.
    Subscribes before replaying so nothing is missed; dedupes/gap-fills by seq."""
    pubsub = bus.redis.pubsub()
    await pubsub.subscribe(channel(run_id))
    last = after
    try:
        for ev in await bus.list_after(run_id, last):
            last = ev.seq
            yield ev
            if ev.terminal:
                return
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=keepalive)
            if msg is None:
                yield None
                continue
            ev = EventOut.model_validate_json(msg["data"])
            if ev.seq <= last:
                continue
            batch = [ev]
            if ev.seq > last + 1:  # missed some: fill the gap from the store
                batch = await bus.list_after(run_id, last)
            for e in batch:
                last = e.seq
                yield e
                if e.terminal:
                    return
    finally:
        await pubsub.unsubscribe(channel(run_id))
        await pubsub.aclose()
