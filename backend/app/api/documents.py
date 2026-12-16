from fastapi import APIRouter, HTTPException, Request, UploadFile

from app.knowledge.parse import IngestError

router = APIRouter()
MAX_BYTES = 25 * 1024 * 1024


def _out(d, cached=None) -> dict:
    out = {"id": str(d.id), "name": d.name, "mime": d.mime, "file_hash": d.file_hash}
    return out | ({"cached": cached} if cached is not None else {})


@router.post("/documents")
async def upload(file: UploadFile, request: Request):
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "file too large (max 25 MB)")
    try:
        doc, cached = await request.app.state.kb.ingest(file.filename or "upload", data)
    except IngestError as e:
        raise HTTPException(422, str(e)) from e
    return _out(doc, cached)


@router.get("/documents")
async def list_documents(request: Request):
    return [_out(d) for d in await request.app.state.kb.list_documents()]
