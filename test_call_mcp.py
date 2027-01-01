"""Client gọi tool tra cứu tóm tắt báo (get_newspapers) qua MCP server LOCAL.

Kết nối tới MCP server đang chạy ở local rồi gọi tool ``get_newspapers`` và in
kết quả. Dùng để test nhanh tool mà không cần deploy.

Chạy MCP server trước (từ thư mục ``mcp-server``):
    uv run custom-mcp-server
"""

from __future__ import annotations

import asyncio
import concurrent.futures
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

# MCP server local. Cổng 8000 đang bị backend API chiếm nên MCP chạy ở 8001.
MCP_URL = "http://127.0.0.1:8001/mcp"

# Tên tool trên MCP server.
MCP_TOOL_NAME = "get_newspapers"

# Số bản ghi mặc định trả về.
DEFAULT_LIMIT = 50


def _extract_text(result: Any) -> str:
    """Ghép câu trả lời text từ các content block của MCP ``CallToolResult``."""
    return "\n".join(
        block.text for block in result.content or [] if getattr(block, "text", None)
    )


async def _call_mcp_tool(
    date_from: str, date_to: str, limit: int = DEFAULT_LIMIT
) -> str:
    """Gọi tool ``get_newspapers`` trên MCP server local."""
    arguments: dict[str, Any] = {
        "date_from": date_from,
        "date_to": date_to,
        "limit": limit,
    }
    # Local không cần xác thực; streamable_http_client tự tạo HTTP client mặc định.
    async with streamable_http_client(MCP_URL) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(MCP_TOOL_NAME, arguments=arguments)

    text = _extract_text(result)
    if result.is_error:
        raise RuntimeError(f"MCP tool '{MCP_TOOL_NAME}' lỗi: {text}")
    return text


def _run_sync(coro: Any) -> str:
    """Chạy coroutine từ ngữ cảnh đồng bộ.

    Nếu thread hiện tại đã có event loop đang chạy, chạy coroutine ở thread
    riêng để tránh lỗi "event loop is already running".
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def get_newspapers(date_from: str, date_to: str, limit: int = DEFAULT_LIMIT) -> str:
    """Lấy tóm tắt báo trong khoảng ngày qua MCP server local.

    Args:
        date_from: Ngày bắt đầu (YYYY-MM-DD).
        date_to: Ngày kết thúc (YYYY-MM-DD).
        limit: Số bản ghi tối đa trả về (mặc định 50).
    """
    return _run_sync(_call_mcp_tool(date_from, date_to, limit=limit))


if __name__ == "__main__":
    print(get_newspapers("2026-12-30", "2026-12-30"))
