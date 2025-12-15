# web_crawl_mcp.py

from fastmcp import FastMCP
from fastmcp.prompts import Prompt
import uvicorn
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from web_crawler import WebSearchAndCrawler  # 👈 import from separate file


# ============================================================
# MCP SERVER CONFIGURATION
# ============================================================

mcp = FastMCP(
    name="Web Crawler MCP Server",
    instructions="""
This MCP server provides tools for:
- Searching the web using DuckDuckGo HTML
- Crawling pages into clean Markdown (respecting robots.txt)
"""
)

# single shared instance
web_agent = WebSearchAndCrawler(max_results=10)


# ============================================================
# MCP TOOLS
# ============================================================

@mcp.tool()
def hello()->dict:
    return {"result":"hello"}

@mcp.tool()
def search_web(query: str) -> dict:
    """
    Search the web for a query.

    Returns:
      {
        "answer": str,
        "results": [
          { "title": str, "snippet": str, "url": str }, ...
        ]
      }
    """
    return web_agent.search(query)


@mcp.tool()
def crawl_page(url: str) -> dict:
    """
    Crawl a single URL into Markdown.

    Returns:
      {
        "url": str,
        "allowed": bool,    # robots.txt permission
        "markdown": str     # markdown content (empty if disallowed)
      }
    """
    return web_agent.crawl_to_markdown(url)


@mcp.tool()
def crawl_many(urls: list[str]) -> list[dict]:
    """
    Crawl multiple URLs into Markdown.

    Returns a list of:
      {
        "url": str,
        "allowed": bool,
        "markdown": str
      }
    """
    return web_agent.crawl_many(urls)


# ============================================================
# SERVER STARTUP
# ============================================================

if __name__ == "__main__":
    host = os.getenv("MCP_HOST", "0.0.0.0")
    port = int(os.getenv("MCP_PORT", "7007"))
    path = os.getenv("MCP_PATH", "/mcp")

    print("=" * 60)
    print("🚀 Web Crawler MCP Server")
    print("=" * 60)
    print(f"Server Name: {mcp.name}")
    print(f"Transport: Streamable HTTP")
    print(f"Endpoint: http://{host}:{port}{path}")
    print(f"Inspector: MCPJam Inspector (or other MCP client)")
    print("=" * 60)

    mcp_app = mcp.http_app(path=path)
    app = FastAPI(lifespan=mcp_app.lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["mcp-session-id", "mcp-protocol-version"],
    )
    app.mount("", mcp_app)
    uvicorn.run(app, host=host, port=port, log_level="info")
