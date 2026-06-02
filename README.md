# Stateless Python MCP Server

A small Python MCP server built with `FastMCP`. The main HTTP server uses
stateless initialization, JSON responses, and a FastAPI wrapper so it can be
served as a normal web application.

This project is useful as a starter template for exposing Python functions as
MCP tools over Streamable HTTP.

## What This Server Includes

- Stateless MCP HTTP server initialization with `stateless_http=True`
- JSON response mode with `json_response=True`
- FastAPI app lifecycle management for the MCP session manager
- Streamable HTTP MCP endpoint mounted at `/`
- Health check endpoint at `/health`
- RAG router tool that can use Qdrant vector search, Neo4j graph search, hybrid
  retrieval, or graph-expanded vector retrieval
- Example MCP tools:
  - `add`
  - `greet`
  - `get_user_by_id`
  - `rag_search`
  - `multiply` in the standalone `server.py` example

## Project Structure

```text
.
├── app.py          # FastAPI + stateless MCP HTTP server
├── tools/
│   └── rag.py      # RAG router implementation for Qdrant + Neo4j
├── server.py       # Minimal FastMCP-only example
├── main.py         # Basic Python entry point
├── pyproject.toml  # Project metadata and dependencies
├── uv.lock         # Locked dependency versions
└── README.md       # Project documentation
```

## Requirements

- Python `3.10` or newer
- `uv` package manager

Install `uv` if it is not already available:

```bash
pip install uv
```

## Installation

From the project root:

```bash
uv sync
```

This installs the dependencies from `pyproject.toml` and `uv.lock`.

## Environment Variables

Configure Qdrant and Neo4j before using `rag_search`:

```bash
export QDRANT_URL="http://localhost:6333"
export QDRANT_COLLECTION="documents"
export QDRANT_API_KEY=""

export NEO4J_URI="bolt://localhost:7687"
export NEO4J_USER="neo4j"
export NEO4J_PASSWORD="your-password"
export NEO4J_DATABASE="neo4j"
```

If you keep these in `.env`, source the file before starting the server:

```bash
source .env
```

## Running The HTTP MCP Server

Start the FastAPI application from `app.py`:

```bash
uv run uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

The server will be available at:

```text
http://localhost:8000
```

Health check:

```bash
curl http://localhost:8000/health
```

Expected response:

```json
{
  "status": "healthy"
}
```

## MCP Server Initialization

The MCP server is initialized in [app.py](app.py):

```python
from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "Stateless Python MCP Server",
    stateless_http=True,
    json_response=True,
)
```

Important options:

| Option | Description |
| --- | --- |
| `stateless_http=True` | Runs the MCP HTTP server without storing client session state between requests. |
| `json_response=True` | Returns JSON responses instead of Server-Sent Events style responses. |

The FastAPI lifecycle starts the MCP session manager:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(mcp.session_manager.run())
        yield
```

The MCP app is mounted into FastAPI:

```python
app = FastAPI(lifespan=lifespan)
app.mount("/", mcp.streamable_http_app())
```

## Available Tools

### `add`

Adds two numbers.

Input:

```json
{
  "a": 2,
  "b": 3
}
```

Output:

```json
5
```

Implementation:

```python
@mcp.tool()
async def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b
```

### `greet`

Returns a greeting message.

Input:

```json
{
  "name": "Surender"
}
```

Output:

```text
Hello, Surender!
```

Implementation:

```python
@mcp.tool()
async def greet(name: str) -> str:
    """Greet a user."""
    return f"Hello, {name}!"
```

### `get_user_by_id`

Returns demo user details for a provided user ID.

Input:

```json
{
  "user_id": 1
}
```

Output:

```json
{
  "id": 1,
  "name": "Demo User",
  "status": "active"
}
```

Implementation:

```python
class UserResult(TypedDict):
    id: int
    name: str
    status: str


@mcp.tool()
async def get_user_by_id(user_id: int) -> UserResult:
    """Get user details by ID."""
    return {
        "id": user_id,
        "name": "Demo User",
        "status": "active",
    }
```

### `rag_search`

Routes a knowledge-base question to the best retrieval strategy.

Supported strategies:

| Strategy | Uses |
| --- | --- |
| `vector` | Qdrant vector search over indexed document chunks. |
| `graph` | Neo4j graph search over entities, concepts, documents, or relationships. |
| `hybrid` | Runs Qdrant and Neo4j retrieval together. |
| `graph_expanded_vector` | Finds related graph entities/documents, then uses them to filter Qdrant chunks. |
| `auto` | Chooses a strategy from the query text. Relationship-style questions route to hybrid search; other questions route to vector search. |

Input:

```json
{
  "query": "Which services depend on the payment system?",
  "strategy": "hybrid",
  "limit": 5,
  "tenant_id": "tenant-123"
}
```

Output shape:

```json
{
  "answer": "RAG context retrieved successfully...",
  "strategy_used": "hybrid",
  "sources": [],
  "vector_matches": [],
  "graph_matches": []
}
```

Implementation entry point:

```python
@mcp.tool()
async def rag_search(
    query: str,
    strategy: RagStrategy = RagStrategy.auto,
    limit: int = 5,
    tenant_id: str | None = None,
) -> RagResult:
    """Search the knowledge base using vector, graph, hybrid, or auto RAG."""
    return await rag_search_impl(query, strategy, limit, tenant_id)
```

The current `embed_query()` and `generate_answer()` functions in
[tools/rag.py](tools/rag.py) are intentionally placeholders. Connect
`embed_query()` to the same embedding model used when indexing Qdrant, and
connect `generate_answer()` to your LLM if you want final natural-language
answers instead of retrieved context.

## Planned RAG Admin Tools

The first production-facing RAG tool should stay simple:

```text
rag_search
```

Keep low-level Qdrant and Neo4j behavior internal until the main retrieval flow
is stable. Later, add these admin/debug MCP tools for development, operations,
and indexing workflows.

| Future tool | Purpose | Suggested access |
| --- | --- | --- |
| `rag_debug_retrieval` | Show selected strategy, generated filters, vector matches, graph matches, and context before answer generation. | Developer/admin only |
| `rag_list_collections` | List available Qdrant collections and basic metadata so you can verify indexing targets. | Developer/admin only |
| `rag_graph_schema` | Inspect Neo4j labels, relationship types, and common graph properties. | Developer/admin only |
| `rag_reindex_document` | Re-embed and re-ingest one document into Qdrant and refresh related graph nodes/relationships in Neo4j. | Admin only |

Recommended future signatures:

```python
@mcp.tool()
async def rag_debug_retrieval(
    query: str,
    strategy: RagStrategy = RagStrategy.auto,
    limit: int = 5,
    tenant_id: str | None = None,
) -> dict:
    """Debug the retrieval pipeline without hiding intermediate results."""


@mcp.tool()
async def rag_list_collections() -> dict:
    """List Qdrant collections available to the RAG server."""


@mcp.tool()
async def rag_graph_schema() -> dict:
    """Return Neo4j labels, relationship types, and graph schema hints."""


@mcp.tool()
async def rag_reindex_document(
    document_id: str,
    tenant_id: str | None = None,
    force: bool = False,
) -> dict:
    """Reindex one document into Qdrant and Neo4j."""
```

Security note: these tools can expose internal schema details or modify indexed
data, so keep them behind authentication and avoid exposing them to normal MCP
users by default.

## Adding New Tools

Add new tools in [app.py](app.py) by decorating async functions with
`@mcp.tool()`.

Example:

```python
@mcp.tool()
async def subtract(a: int, b: int) -> int:
    """Subtract b from a."""
    return a - b
```

Tool guidelines:

- Use clear function names because they become MCP tool names.
- Add a useful docstring because MCP clients use it to describe the tool.
- Use type hints for every argument and return value.
- Return JSON-serializable values such as strings, numbers, lists, and dicts.
- Use `TypedDict` or typed models when returning structured objects.

## Testing With MCP Inspector

You can test this server with the MCP Inspector:

```bash
uv run mcp dev app.py
```

For the standalone `server.py` example:

```bash
uv run mcp dev server.py
```

Use the Inspector UI to list tools and call them with sample inputs.

## Testing With Curl

This server mounts the Streamable HTTP MCP app at `/`, so the MCP endpoint is:

```text
http://127.0.0.1:8000/mcp
```

List tools:

```bash
curl -X POST http://127.0.0.1:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{
    "jsonrpc": "2.0",
    "id": 10,
    "method": "tools/list",
    "params": {}
  }'
```

Call `rag_search`:

```bash
curl -X POST http://127.0.0.1:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{
    "jsonrpc": "2.0",
    "id": 11,
    "method": "tools/call",
    "params": {
      "name": "rag_search",
      "arguments": {
        "query": "Explain how onboarding is connected to KYC verification",
        "strategy": "auto",
        "limit": 5
      }
    }
  }'
```

Note: vector-based strategies call `embed_query()`. Until that function is
connected to a real embedding model, vector, hybrid, and graph-expanded vector
calls will raise a clear `NotImplementedError`.

## Using This Server In Another MCP Client

Run this server first:

```bash
uv run uvicorn app:app --host 0.0.0.0 --port 8000
```

Then configure another MCP-compatible client to connect to the Streamable HTTP
endpoint:

```json
{
  "mcpServers": {
    "stateless-python-mcp": {
      "type": "streamable-http",
      "url": "http://localhost:8000"
    }
  }
}
```

If your client expects the MCP endpoint path explicitly, use:

```text
http://localhost:8000/
```

## Using This Server From Another Python App

If another Python application needs to expose the same MCP tools, import the
`mcp` object from [app.py](app.py) and mount it into that application's ASGI
server.

Example:

```python
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI

from app import mcp


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(mcp.session_manager.run())
        yield


app = FastAPI(lifespan=lifespan)
app.mount("/mcp", mcp.streamable_http_app())
```

The MCP endpoint will then be:

```text
http://localhost:8000/mcp
```

Client configuration:

```json
{
  "mcpServers": {
    "my-python-tools": {
      "type": "streamable-http",
      "url": "http://localhost:8000/mcp"
    }
  }
}
```

## Adding This To Another MCP Server

There are two common approaches.

### Option 1: Connect To It As A Remote MCP Server

Use this option when you want to keep this project running separately.

1. Start this server with `uvicorn`.
2. Add its HTTP URL to the other MCP client or host configuration.
3. Keep tools in this repository isolated from the other server.

Example configuration:

```json
{
  "mcpServers": {
    "existing-server": {
      "command": "python",
      "args": ["existing_server.py"]
    },
    "stateless-python-mcp": {
      "type": "streamable-http",
      "url": "http://localhost:8000"
    }
  }
}
```

### Option 2: Copy Or Import The Tools

Use this option when you want the tools to live inside another Python MCP
server.

Copy the tool functions and register them on that server's `FastMCP` instance:

```python
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Another MCP Server")


@mcp.tool()
async def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b
```

If the other server is also a FastAPI app, you can reuse the stateless HTTP
pattern from this project:

```python
mcp = FastMCP(
    "Another Stateless MCP Server",
    stateless_http=True,
    json_response=True,
)
```

## Development Notes

- Main HTTP entry point: [app.py](app.py)
- Minimal MCP example: [server.py](server.py)
- The `/health` route is useful for deployment health checks.
- In stateless mode, avoid storing request-specific data in global variables.
- For production, place this behind your normal API gateway or reverse proxy.
- Add authentication at the FastAPI/proxy layer if these tools expose private data.

## Common Commands

```bash
# Install dependencies
uv sync

# Run the HTTP MCP server
uv run uvicorn app:app --host 0.0.0.0 --port 8000 --reload

# Check health
curl http://localhost:8000/health

# Open MCP Inspector for app.py
uv run mcp dev app.py

# Open MCP Inspector for server.py
uv run mcp dev server.py
```
