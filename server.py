from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "Stateless Python MCP Server",
    stateless_http=True,
    json_response=True,
)


@mcp.tool()
async def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b


@mcp.tool()
async def multiply(a: int, b: int) -> int:
    """Multiply two numbers."""
    return a * b