import hashlib
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import EMBED_DIM, Chunk, Document
from app.knowledge.chunk import chunk_segments
from app.knowledge.parse import IngestError, parse_document
from app.llm.adapter import LLM

# nomic-embed-text expects task prefixes; they noticeably improve retrieval.
DOC_PREFIX, QUERY_PREFIX = "search_document: ", "search_query: "
EMBED_BATCH = 16
CANDIDATES = 30
RRF_K = 60
MIME = {".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/markdown",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


@dataclass
class Hit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document: str
    page: int | None
    heading: str | None
    text: str
    score: float

    def to_dict(self) -> dict:
        return {"chunk_id": str(self.chunk_id), "document": self.document, "page": self.page,
                "heading": self.heading, "text": self.text, "score": round(self.score, 5)}


def rrf(rank_lists: list[list], k: int = RRF_K) -> dict:
    """Reciprocal rank fusion: score(item) = sum over lists of 1 / (k + rank)."""
    scores: dict = {}
    for lst in rank_lists:
        for rank, item in enumerate(lst, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return scores


def or_query(text: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", text.lower())
    return " | ".join(dict.fromkeys(words))


class KnowledgeBase:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], llm: LLM, upload_dir: Path):
        self.sessions, self.llm, self.upload_dir = sessions, llm, Path(upload_dir)

    async def ingest(self, filename: str, data: bytes) -> tuple[Document, bool]:
        """Returns (document, cached). The same file bytes are never parsed or embedded twice."""
        file_hash = hashlib.sha256(data).hexdigest()
        async with self.sessions() as s:
            existing = (await s.execute(select(Document).where(Document.file_hash == file_hash))).scalar_one_or_none()
            if existing:
                return existing, True
        segments = parse_document(filename, data)
        chunks = chunk_segments(segments)
        vectors: list[list[float]] = []
        for i in range(0, len(chunks), EMBED_BATCH):
            # Embed with the clause heading as context (a short clause alone says little); the STORED text stays verbatim.
            batch = [DOC_PREFIX + (f"{c['heading']}\n" if c["heading"] else "") + c["text"] for c in chunks[i:i + EMBED_BATCH]]
            vectors += await self.llm.embed(batch)
        if any(len(v) != EMBED_DIM for v in vectors):
            raise IngestError(f"embedding model must return {EMBED_DIM} dimensions")
        ext = Path(filename).suffix.lower()
        self.upload_dir.mkdir(parents=True, exist_ok=True, mode=0o700)  # private documents: owner-only folder
        (self.upload_dir / f"{file_hash}{ext}").write_bytes(data)  # name pdf_parse can open
        doc = Document(name=filename, file_hash=file_hash, mime=MIME[ext])
        async with self.sessions() as s, s.begin():
            s.add(doc)
            await s.flush()
            s.add_all(Chunk(document_id=doc.id, idx=c["idx"], page=c["page"], heading=c["heading"],
                            text=c["text"], embedding=v) for c, v in zip(chunks, vectors, strict=True))
        return doc, False

    async def list_documents(self) -> list[Document]:
        async with self.sessions() as s:
            return list((await s.execute(select(Document).order_by(Document.created_at.desc()))).scalars())

    async def search(self, query: str, top_k: int = 8, document_ids: list[uuid.UUID] | None = None) -> list[Hit]:
        """Hybrid search: Postgres full-text + pgvector cosine, fused with RRF."""
        [qvec] = await self.llm.embed([QUERY_PREFIX + query])
        scope = [Chunk.document_id.in_(document_ids)] if document_ids else []
        async with self.sessions() as s:
            vec_ids = (await s.execute(
                select(Chunk.id).where(*scope).order_by(Chunk.embedding.cosine_distance(qvec)).limit(CANDIDATES)
            )).scalars().all()
            fts_ids: list = []
            if (q := or_query(query)):
                tsq = func.to_tsquery("english", q)
                fts_ids = (await s.execute(
                    select(Chunk.id).where(*scope, Chunk.tsv.op("@@")(tsq))
                    .order_by(func.ts_rank_cd(Chunk.tsv, tsq).desc()).limit(CANDIDATES)
                )).scalars().all()
            scores = rrf([list(vec_ids), list(fts_ids)])
            top = sorted(scores, key=scores.get, reverse=True)[:top_k]
            if not top:
                return []
            rows = (await s.execute(
                select(Chunk, Document.name).join(Document, Document.id == Chunk.document_id).where(Chunk.id.in_(top))
            )).all()
        by_id = {c.id: (c, name) for c, name in rows}
        return [Hit(i, by_id[i][0].document_id, by_id[i][1], by_id[i][0].page, by_id[i][0].heading,
                    by_id[i][0].text, scores[i]) for i in top]
