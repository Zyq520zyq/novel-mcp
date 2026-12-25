"""Command-line entry point for the novel-mcp MCP server."""

from __future__ import annotations

import os

from .server import mcp


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def main() -> None:
    """Run over stdio by default, or over HTTP for remote hosts.

    Environment variables:
    - NOVEL_MCP_TRANSPORT: stdio (default), sse, streamable-http
    - NOVEL_MCP_HOST: default 127.0.0.1
    - NOVEL_MCP_PORT: default 8000
    - NOVEL_MCP_PATH: default /mcp (Streamable HTTP)
    """
    transport = _env("NOVEL_MCP_TRANSPORT", "stdio").lower() or "stdio"
    if transport == "stdio":
        mcp.run()
        return

    host = _env("NOVEL_MCP_HOST", "127.0.0.1") or "127.0.0.1"
    port_text = _env("NOVEL_MCP_PORT", "8000") or "8000"
    try:
        port = int(port_text)
    except ValueError as exc:
        raise SystemExit("NOVEL_MCP_PORT 必须是整数") from exc

    if transport == "streamable-http":
        path = _env("NOVEL_MCP_PATH", "/mcp") or "/mcp"
        if not path.startswith("/"):
            path = "/" + path
        mcp.run(
            transport="streamable-http",
            host=host,
            port=port,
            streamable_http_path=path,
        )
        return

    if transport == "sse":
        mcp.run(transport="sse", host=host, port=port)
        return

    raise SystemExit(
        "NOVEL_MCP_TRANSPORT 只支持 stdio、sse、streamable-http，"
        f"当前是：{transport}"
    )


if __name__ == "__main__":
    main()
