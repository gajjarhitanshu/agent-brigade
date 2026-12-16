from pydantic import BaseModel, Field

from app.tools.registry import Tool, ToolContext, ToolError


class KbArgs(BaseModel):
    query: str = Field(min_length=2, description="What to look for, in natural language")
    top_k: int = Field(8, ge=1, le=8)


async def _run(a: KbArgs, ctx: ToolContext) -> list[dict]:
    kb = ctx.extras.get("kb")
    if kb is None:
        raise ToolError("knowledge base is not available")
    hits = await kb.search(a.query, a.top_k, ctx.extras.get("document_ids"))
    return [h.to_dict() for h in hits]


kb_search = Tool("kb_search", "Search the uploaded documents. Returns passages with chunk_id, document and page; "
                 "cite chunk_id for every claim.", KbArgs, _run)
