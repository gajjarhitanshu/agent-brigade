"""Tool registry. Tools take validated args + a ToolContext and return JSON-serialisable data.
Errors are returned to the model as {"error": ...} so a waiter can recover, never raised into the graph."""
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

# Every tool a pack may name. kb_search is registered in step 6.
ALL_TOOL_NAMES = {"pdf_parse", "calculator", "kb_search"}


class ToolError(Exception):
    """Expected failure with a message the model can act on."""


@dataclass
class ToolContext:
    upload_dir: Path = Path("uploads")
    extras: dict[str, Any] = field(default_factory=dict)  # e.g. kb search handle (step 6)


@dataclass
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    fn: Callable[[Any, ToolContext], Awaitable[Any]]

    def spec(self) -> dict:
        schema = self.args.model_json_schema()
        schema.pop("title", None)
        return {"type": "function",
                "function": {"name": self.name, "description": self.description, "parameters": schema}}


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool '{tool.name}' already registered")
        self._tools[tool.name] = tool

    def names(self) -> set[str]:
        return set(self._tools)

    def specs(self, allowed: list[str]) -> list[dict]:
        """LLM tool specs for exactly the tools a role is allowed to use."""
        return [self._tools[n].spec() for n in allowed if n in self._tools]

    async def call(self, name: str, raw_args: dict, ctx: ToolContext, allowed: list[str] | None = None) -> dict:
        if allowed is not None and name not in allowed:
            return {"error": f"tool '{name}' is not allowed for this role"}
        tool = self._tools.get(name)
        if tool is None:
            return {"error": f"unknown tool '{name}'"}
        try:
            args = tool.args.model_validate(raw_args)
        except ValidationError as e:
            return {"error": "invalid arguments: " + "; ".join(
                f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())}
        try:
            return {"result": await tool.fn(args, ctx)}
        except ToolError as e:
            return {"error": str(e)}
