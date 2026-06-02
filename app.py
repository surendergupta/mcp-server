from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP

from typing import TypedDict

from tools.rag import RagResult, RagStrategy, rag_search_impl

mcp = FastMCP(
    "Stateless Python MCP Server",
    stateless_http=True,
    json_response=True,
)

class UserResult(TypedDict):
    id: int
    name: str
    status: str


@mcp.tool()
async def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b


@mcp.tool()
async def greet(name: str) -> str:
    """Greet a user."""
    return f"Hello, {name}!"

# @mcp.tool()
# async def get_user_by_id(user_id: int) -> dict:
#     """Get user details by ID."""
#     return {
#         "id": user_id,
#         "name": "Demo User",
#         "status": "active",
#     }

@mcp.tool()
async def get_user_by_id(user_id: int) -> UserResult:
    """Get user details by ID."""
    return {
        "id": user_id,
        "name": "Demo User",
        "status": "active",
    }

@mcp.tool()
async def rag_search(
    query: str,
    strategy: RagStrategy = RagStrategy.auto,
    limit: int = 5,
    tenant_id: str | None = None,
) -> RagResult:
    """
    Search the knowledge base using vector, graph, hybrid, or auto RAG.

    Use this tool when the user asks questions that require information from
    indexed documents, Qdrant vector search, or Neo4j graph relationships.
    """
    return await rag_search_impl(
        query=query,
        strategy=strategy,
        limit=limit,
        tenant_id=tenant_id,
    )

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(mcp.session_manager.run())
        yield


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health():
    return JSONResponse({"status": "healthy"})


app.mount("/", mcp.streamable_http_app())
