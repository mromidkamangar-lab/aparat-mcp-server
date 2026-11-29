import hmac
import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from aparat_client import AparatClient

API_KEY = os.getenv("MCP_API_KEY", "").strip()
client = AparatClient()

mcp = MCPServer("aparat-mcp")

async def _run_tool(coro):
    try:
        return await coro
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(f"{type(exc).__name__}: {exc}") from exc



@mcp.tool()
async def verify_channel() -> dict[str, Any]:
    """Verify and return the active Aparat channel name, username, and ID before/after uploads."""
    return await _run_tool(client.verify_channel())


@mcp.tool()
async def whoami() -> dict[str, Any]:
    """Alias for verify_channel: returns active Aparat channel identity."""
    return await _run_tool(client.verify_channel())


@mcp.tool()
async def list_categories() -> list[dict[str, Any]]:
    """List official Aparat video categories with their IDs and names."""
    return await _run_tool(client.list_categories())


@mcp.tool()
async def list_my_videos(limit: int = 50, search_title: str = "") -> dict[str, Any]:
    """List channel videos and check if a title already exists to avoid duplicate uploads."""
    return await _run_tool(client.list_my_videos(limit=limit, search_title=search_title))


@mcp.tool()
async def list_playlists() -> list[dict[str, Any]]:
    """List playlists in the active Aparat channel."""
    return await _run_tool(client.list_playlists())


@mcp.tool()
async def create_playlist(title: str, description: str = "") -> dict[str, Any]:
    """Create a new playlist in the active Aparat channel (e.g., per book series)."""
    return await _run_tool(client.create_playlist(title=title, description=description))


@mcp.tool()
async def upload_video(
    file_path_or_url: str,
    title: str,
    description: str = "",
    tags: list[str] | str = "",
    category_id: str | int = "3",
    playlist_id: str | None = None,
    cover_path_or_url: str | None = None,
    status: str = "draft",
    description_parts: dict[str, Any] | None = None,
    append_defaults: bool = False,
) -> dict[str, Any]:
    """Upload a video to Aparat with normalized plain-text description (or structured description_parts + optional channel defaults), category, playlist, optional cover, and status."""
    return await _run_tool(client.upload_video(
        file_path_or_url=file_path_or_url,
        title=title,
        description=description,
        tags=tags,
        category_id=category_id,
        playlist_id=playlist_id,
        cover_path_or_url=cover_path_or_url,
        status=status,
        description_parts=description_parts,
        append_defaults=append_defaults,
    ))


@mcp.tool()
async def get_video_status(uid: str) -> dict[str, Any]:
    """Check video processing status by UID and return Aparat URL plus iframe & script embed codes."""
    return await _run_tool(client.get_video_status(uid=uid))


@mcp.tool()
async def update_video(
    uid: str,
    status: str | None = None,
    title: str | None = None,
    description: str | None = None,
    description_parts: dict[str, Any] | None = None,
    append_defaults: bool = False,
) -> dict[str, Any]:
    """Update an existing Aparat video's status ('public' or 'draft'), title, or normalized description / description_parts (with optional channel defaults)."""
    return await _run_tool(client.update_video(
        uid=uid,
        status=status,
        title=title,
        description=description,
        description_parts=description_parts,
        append_defaults=append_defaults,
    ))


@mcp.tool()
async def publish_video(uid: str) -> dict[str, Any]:
    """Publish an existing draft Aparat video (sets status to 'public') and return its public URL, cover_url, and embed codes."""
    return await _run_tool(client.publish_video(uid=uid))


@mcp.tool()
async def get_channel_defaults(channel: str | None = None) -> dict[str, Any]:
    """Get saved per-channel default description sections and footer."""
    return await _run_tool(client.get_channel_defaults(channel=channel))


@mcp.tool()
async def set_channel_defaults(
    footer: str = "",
    sections: list[dict[str, Any]] | None = None,
    channel: str | None = None,
) -> dict[str, Any]:
    """Save per-channel default description sections and footer (auto-normalized) for append_defaults=true."""
    return await _run_tool(client.set_channel_defaults(footer=footer, sections=sections, channel=channel))


@mcp.tool()
async def delete_video(uid: str) -> dict[str, Any]:
    """Delete a video by UID from the active Aparat channel."""
    return await _run_tool(client.delete_video(uid=uid))


mcp_app = mcp.streamable_http_app(
    streamable_http_path="/",
    stateless_http=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Aparat MCP Server", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def api_key_middleware(request: Request, call_next):
    if request.url.path in ("/health", "/aparat-mcp/health"):
        return await call_next(request)
    provided = request.headers.get("x-api-key", "")
    if not API_KEY or not hmac.compare_digest(provided, API_KEY):
        return JSONResponse({"error": "Unauthorized: invalid or missing X-API-Key"}, status_code=401)
    return await call_next(request)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "aparat-mcp",
        "transport": "streamable-http",
        "credentials_configured": client.credentials_configured(),
    }


app.mount("/mcp", mcp_app)
app.mount("/", mcp_app)
