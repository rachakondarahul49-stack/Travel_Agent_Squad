"""Retrieval for the itinerary agent (RAG).

Two retrievers with the same interface, ``search(city, query, k) -> list[Doc]``:

* PgVectorRetriever: Gemini embeddings (768 dims) + Supabase pgvector, as in
  sir's deployment guide. Used when both GEMINI_API_KEY and DATABASE_URL are
  set. Load the documents once with ``python seed_rag.py``.
* LocalRetriever: keyword scoring over the same documents in memory. Used in
  tests, offline, and as a fallback if the database call fails.
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field

from travel_agents.data.destinations import CITIES

log = logging.getLogger(__name__)

# Tried in order; set GEMINI_EMBED_MODEL in .env to put your own first.
DEFAULT_EMBED_MODELS = ("gemini-embedding-2", "gemini-embedding-001")
EMBED_DIM = 768
EMBED_BATCH = 50


def embed_models() -> list[str]:
    custom = os.getenv("GEMINI_EMBED_MODEL", "").strip()
    return list(dict.fromkeys([m for m in (custom, *DEFAULT_EMBED_MODELS) if m]))


@dataclass(frozen=True)
class Doc:
    id: str
    city: str
    title: str
    text: str
    tags: tuple[str, ...] = ()
    cost_inr: float = 0
    hours: float = 2
    kind: str = "attraction"
    metadata: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def content(self) -> str:
        return f"{self.title} ({self.city}). {self.text} Tags: {', '.join(self.tags)}."


def all_docs() -> list[Doc]:
    docs = []
    for city, info in CITIES.items():
        for i, (name, tags, cost, hours, desc) in enumerate(info["attractions"]):
            docs.append(Doc(id=f"{city.lower()}-{i}", city=city, title=name, text=desc,
                            tags=tuple(tags), cost_inr=cost, hours=hours))
    return docs


_DOCS = {d.id: d for d in all_docs()}
_WORD = re.compile(r"[a-z]+")


class LocalRetriever:
    name = "local"

    def search(self, city: str, query: str, k: int = 8) -> list[Doc]:
        words = set(_WORD.findall(query.lower()))
        scored = []
        for d in _DOCS.values():
            if d.city != city:
                continue
            tag_hits = len(words & set(d.tags))
            text_hits = len(words & set(_WORD.findall(d.content.lower())))
            scored.append((2 * tag_hits + text_hits, d.id, d))
        scored.sort(key=lambda t: (-t[0], t[1]))
        return [d for _, _, d in scored[:k]]


def embed(texts: list[str], task_type: str) -> list[list[float]]:
    """Embed texts, falling back to the next model if one is not available (404)."""
    from google import genai
    from google.genai import errors, types

    client = genai.Client()
    config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBED_DIM)
    last_exc: Exception | None = None
    for model in embed_models():
        try:
            out: list[list[float]] = []
            for i in range(0, len(texts), EMBED_BATCH):
                resp = client.models.embed_content(model=model, contents=texts[i:i + EMBED_BATCH], config=config)
                out += [e.values for e in resp.embeddings]
            return out
        except errors.ClientError as exc:
            if exc.code != 404:
                raise
            log.warning("Embedding model %s not available, trying the next one", model)
            last_exc = exc
    raise RuntimeError(f"No embedding model available (tried {embed_models()})") from last_exc


def _vec(v: list[float]) -> str:
    return "[" + ",".join(str(x) for x in v) + "]"


class PgVectorRetriever:
    name = "pgvector"

    def __init__(self, url: str):
        self.url = url

    _cache: dict[tuple[str, str, int], list[Doc]] = {}

    def search(self, city: str, query: str, k: int = 8) -> list[Doc]:
        """Same city + query -> same documents, so answers are cached (saves an embedding call and a DB trip)."""
        key = (city, query, k)
        if key in self._cache:
            return list(self._cache[key])
        docs = self._search(city, query, k)
        if docs:
            if len(self._cache) > 500:
                self._cache.clear()
            self._cache[key] = list(docs)
        return docs

    def _search(self, city: str, query: str, k: int = 8) -> list[Doc]:
        import psycopg

        qv = _vec(embed([query], "RETRIEVAL_QUERY")[0])
        with psycopg.connect(self.url, connect_timeout=15, prepare_threshold=None) as conn:
            rows = conn.execute(
                "select metadata->>'doc_id' from destination_docs where metadata->>'city' = %s "
                "order by embedding <=> %s::vector limit %s",
                (city, qv, k),
            ).fetchall()
        return [_DOCS[r[0]] for r in rows if r[0] in _DOCS]

    def seed(self) -> int:
        import psycopg

        docs = list(_DOCS.values())
        vectors = embed([d.content for d in docs], "RETRIEVAL_DOCUMENT")
        with psycopg.connect(self.url, connect_timeout=15, prepare_threshold=None) as conn:
            conn.execute(SCHEMA_SQL)
            conn.execute("delete from destination_docs")
            for d, v in zip(docs, vectors):
                meta = {"doc_id": d.id, "city": d.city, "tags": list(d.tags)}
                conn.execute(
                    "insert into destination_docs (content, metadata, embedding) values (%s, %s, %s::vector)",
                    (d.content, json.dumps(meta), _vec(v)),
                )
        return len(docs)


SCHEMA_SQL = f"""
create extension if not exists vector;
create table if not exists destination_docs (
    id bigserial primary key,
    content text not null,
    metadata jsonb default '{{}}'::jsonb,
    embedding vector({EMBED_DIM})
);
"""


class FallbackRetriever:
    """Try pgvector first; on any error use the local retriever."""

    def __init__(self, primary, fallback):
        self.primary, self.fallback = primary, fallback
        self.name = primary.name
        self.last_error: str | None = None

    def search(self, city: str, query: str, k: int = 8) -> list[Doc]:
        try:
            docs = self.primary.search(city, query, k)
            if docs:
                self.last_error = None
                return docs
            self.last_error = "vector search returned nothing (did you run seed_rag.py?)"
        except Exception as exc:
            log.warning("pgvector search failed: %s", exc)
            self.last_error = f"vector search failed: {exc}"
        return self.fallback.search(city, query, k)


def get_retriever():
    url = os.getenv("DATABASE_URL")
    if url and os.getenv("GEMINI_API_KEY"):
        return FallbackRetriever(PgVectorRetriever(url), LocalRetriever())
    return LocalRetriever()
