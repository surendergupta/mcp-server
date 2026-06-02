import os
from enum import Enum
from typing import Any, Literal

from neo4j import AsyncGraphDatabase
from pydantic import BaseModel, Field
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchAny, MatchValue


QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "documents")

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", "neo4j")
DEFAULT_LIMIT = 5
MAX_LIMIT = int(os.getenv("RAG_MAX_LIMIT", "20"))


qdrant = AsyncQdrantClient(
    url=QDRANT_URL,
    api_key=QDRANT_API_KEY,
    check_compatibility=False,
)

neo4j_driver = AsyncGraphDatabase.driver(
    NEO4J_URI,
    auth=(NEO4J_USER, NEO4J_PASSWORD),
)


class RagStrategy(str, Enum):
    vector = "vector"
    graph = "graph"
    hybrid = "hybrid"
    graph_expanded_vector = "graph_expanded_vector"
    auto = "auto"


class RagSource(BaseModel):
    source_id: str | None = None
    title: str | None = None
    url: str | None = None
    score: float | None = None
    source_type: Literal["vector", "graph"]


class RagResult(BaseModel):
    answer: str
    strategy_used: str
    sources: list[RagSource] = Field(default_factory=list)
    vector_matches: list[dict[str, Any]] = Field(default_factory=list)
    graph_matches: list[dict[str, Any]] = Field(default_factory=list)


def normalize_limit(limit: int) -> int:
    return max(1, min(limit, MAX_LIMIT))


async def embed_query(query: str) -> list[float]:
    """
    Replace this with your real embedding logic.

    Important:
    - Use the same embedding model used during indexing.
    - Vector size must match your Qdrant collection vector size.
    """
    raise NotImplementedError("Connect your embedding model here")


def choose_strategy(query: str, strategy: RagStrategy) -> RagStrategy:
    if strategy != RagStrategy.auto:
        return strategy

    q = query.lower()

    graph_keywords = [
        "relationship",
        "connected",
        "depend on",
        "depends on",
        "impact",
        "path",
        "between",
        "who reports to",
        "lineage",
        "depend",
        "dependency",
    ]

    if any(word in q for word in graph_keywords):
        return RagStrategy.hybrid

    return RagStrategy.vector


async def vector_search(
    query: str,
    limit: int = 5,
    tenant_id: str | None = None,
) -> list[dict[str, Any]]:
    limit = normalize_limit(limit)
    query_vector = await embed_query(query)

    query_filter = None
    if tenant_id:
        query_filter = Filter(
            must=[
                FieldCondition(
                    key="tenant_id",
                    match=MatchValue(value=tenant_id),
                )
            ]
        )

    result = await qdrant.query_points(
        collection_name=QDRANT_COLLECTION,
        query=query_vector,
        query_filter=query_filter,
        limit=limit,
        with_payload=True,
    )

    matches: list[dict[str, Any]] = []

    for point in result.points:
        payload = point.payload or {}
        matches.append(
            {
                "id": str(point.id),
                "score": point.score,
                "text": payload.get("text"),
                "title": payload.get("title"),
                "url": payload.get("url"),
                "document_id": payload.get("document_id"),
                "chunk_id": payload.get("chunk_id"),
                "metadata": payload,
            }
        )

    return matches


async def graph_search(
    query: str,
    limit: int = 5,
    tenant_id: str | None = None,
) -> list[dict[str, Any]]:
    """
    Simple graph search example.

    Replace this Cypher with your actual graph schema:
    - Document
    - Entity
    - Concept
    - Chunk
    - relationships like MENTIONS, RELATED_TO, BELONGS_TO
    """

    limit = normalize_limit(limit)
    cypher = """
    MATCH (e)
    WHERE
        ($tenant_id IS NULL OR e.tenant_id = $tenant_id)
        AND (
            toLower(coalesce(e.name, "")) CONTAINS toLower($query)
            OR toLower(coalesce(e.title, "")) CONTAINS toLower($query)
        )
    OPTIONAL MATCH path = (e)-[r]-(neighbor)
    RETURN
        e.document_id AS document_id,
        e.name AS name,
        e.title AS title,
        labels(e) AS labels,
        collect(DISTINCT {
            rel: type(r),
            neighbor: coalesce(neighbor.name, neighbor.title),
            neighbor_labels: labels(neighbor)
        })[0..5] AS neighbors
    LIMIT $limit
    """

    records, _, _ = await neo4j_driver.execute_query(
        cypher,
        query=query,
        limit=limit,
        tenant_id=tenant_id,
        database_=NEO4J_DATABASE,
    )

    matches: list[dict[str, Any]] = []

    for record in records:
        matches.append(
            {
                "document_id": record.get("document_id"),
                "name": record.get("name"),
                "title": record.get("title"),
                "labels": record.get("labels"),
                "neighbors": record.get("neighbors"),
            }
        )

    return matches


async def graph_expanded_vector_search(
    query: str,
    limit: int = 5,
    tenant_id: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Pattern:
    1. Use Neo4j to find related entities/documents.
    2. Use those IDs as filters/boosting context for Qdrant.
    """

    limit = normalize_limit(limit)
    graph_matches = await graph_search(
        query=query,
        limit=limit,
        tenant_id=tenant_id,
    )

    # Example: extract document IDs if your graph returns them.
    # Customize this based on your graph schema.
    document_ids = list({
        item.get("document_id")
        for item in graph_matches
        if item.get("document_id")
    })

    if not document_ids:
        vector_matches = await vector_search(
            query=query,
            limit=limit,
            tenant_id=tenant_id,
        )
        return vector_matches, graph_matches

    query_vector = await embed_query(query)

    qdrant_filter = Filter(
        must=[
            FieldCondition(
                key="document_id",
                match=MatchAny(any=document_ids),
            )
        ]
    )

    result = await qdrant.query_points(
        collection_name=QDRANT_COLLECTION,
        query=query_vector,
        query_filter=qdrant_filter,
        limit=limit,
        with_payload=True,
    )

    vector_matches = []
    for point in result.points:
        payload = point.payload or {}
        vector_matches.append(
            {
                "id": str(point.id),
                "score": point.score,
                "text": payload.get("text"),
                "title": payload.get("title"),
                "url": payload.get("url"),
                "document_id": payload.get("document_id"),
                "chunk_id": payload.get("chunk_id"),
                "metadata": payload,
            }
        )

    return vector_matches, graph_matches


def build_context(
    vector_matches: list[dict[str, Any]],
    graph_matches: list[dict[str, Any]],
) -> str:
    parts: list[str] = []

    if vector_matches:
        parts.append("Vector context:")
        for i, item in enumerate(vector_matches, start=1):
            parts.append(
                f"[V{i}] title={item.get('title')} "
                f"score={item.get('score')} "
                f"text={item.get('text')}"
            )

    if graph_matches:
        parts.append("\nGraph context:")
        for i, item in enumerate(graph_matches, start=1):
            parts.append(
                f"[G{i}] name={item.get('name')} "
                f"title={item.get('title')} "
                f"labels={item.get('labels')} "
                f"neighbors={item.get('neighbors')}"
            )

    return "\n".join(parts)


async def generate_answer(query: str, context: str) -> str:
    """
    Replace with your LLM answer generation.

    For now this returns retrieved context only.
    In production, call your LLM here with:
    - user question
    - vector context
    - graph context
    - citation/source instructions
    """
    return (
        "RAG context retrieved successfully. "
        "Connect your LLM in generate_answer() to produce the final answer.\n\n"
        f"Question: {query}\n\n"
        f"{context}"
    )


async def rag_search_impl(
    query: str,
    strategy: RagStrategy = RagStrategy.auto,
    limit: int = DEFAULT_LIMIT,
    tenant_id: str | None = None,
) -> RagResult:
    limit = normalize_limit(limit)
    selected_strategy = choose_strategy(query, strategy)

    vector_matches: list[dict[str, Any]] = []
    graph_matches: list[dict[str, Any]] = []

    if selected_strategy == RagStrategy.vector:
        vector_matches = await vector_search(query, limit, tenant_id)

    elif selected_strategy == RagStrategy.graph:
        graph_matches = await graph_search(query, limit, tenant_id)

    elif selected_strategy == RagStrategy.hybrid:
        vector_matches = await vector_search(query, limit, tenant_id)
        graph_matches = await graph_search(query, limit, tenant_id)

    elif selected_strategy == RagStrategy.graph_expanded_vector:
        vector_matches, graph_matches = await graph_expanded_vector_search(
            query=query,
            limit=limit,
            tenant_id=tenant_id,
        )

    context = build_context(vector_matches, graph_matches)
    answer = await generate_answer(query, context)

    sources: list[RagSource] = []

    for item in vector_matches:
        sources.append(
            RagSource(
                source_id=item.get("document_id") or item.get("id"),
                title=item.get("title"),
                url=item.get("url"),
                score=item.get("score"),
                source_type="vector",
            )
        )

    for item in graph_matches:
        sources.append(
            RagSource(
                source_id=item.get("name") or item.get("title"),
                title=item.get("title") or item.get("name"),
                score=None,
                source_type="graph",
            )
        )

    return RagResult(
        answer=answer,
        strategy_used=selected_strategy.value,
        sources=sources,
        vector_matches=vector_matches,
        graph_matches=graph_matches,
    )
