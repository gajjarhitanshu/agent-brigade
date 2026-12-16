import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class EventType(StrEnum):
    ORDER_RECEIVED = "order.received"
    PLAN_CREATED = "plan.created"
    WAITER_HIRED = "waiter.hired"
    TASK_STARTED = "task.started"
    TOOL_CALLED = "tool.called"
    KNOWLEDGE_RETRIEVED = "knowledge.retrieved"
    TASK_WAITING = "task.waiting"
    TASK_COMPLETED = "task.completed"
    REVIEW_PASSED = "review.passed"
    REVIEW_REJECTED = "review.rejected"
    APPROVAL_REQUESTED = "approval.requested"
    APPROVAL_GIVEN = "approval.given"
    ORDER_SERVED = "order.served"
    RUN_FAILED = "run.failed"


TERMINAL_TYPES = {EventType.ORDER_SERVED, EventType.RUN_FAILED}


class EventOut(BaseModel):
    run_id: uuid.UUID
    seq: int
    type: EventType
    agent_id: str | None = None
    task_id: str | None = None
    payload: dict = Field(default_factory=dict)
    ts: datetime

    @property
    def terminal(self) -> bool:
        return self.type in TERMINAL_TYPES
