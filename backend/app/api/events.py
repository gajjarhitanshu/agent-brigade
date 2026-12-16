import uuid

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from app.events.stream import stream_events

router = APIRouter()


@router.get("/runs/{run_id}/events")
async def run_events(run_id: uuid.UUID, request: Request, after: int = 0):
    bus = request.app.state.bus

    async def gen():
        async for ev in stream_events(bus, run_id, after):
            if ev is None:
                yield {"comment": "keepalive"}
            else:
                yield {"id": str(ev.seq), "event": ev.type.value, "data": ev.model_dump_json()}

    return EventSourceResponse(gen())
