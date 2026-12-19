"""Client gọi tool tra cứu tin tức doanh nghiệp (business_news) qua MCP server.

Không gọi trực tiếp Databricks Vector Search. Client này kết nối tới MCP server
đã deploy trên Databricks Apps và dùng tool ``business_news`` của server đó:
server tự lo phần sinh embedding + truy vấn Vector Search rồi trả về danh sách
bài báo khớp nhất.

Dùng để test gọi MCP server (dùng cho node agent trong graph_v2).
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import os
from functools import lru_cache
from typing import Any

from databricks.sdk import WorkspaceClient
from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

# MCP server (Databricks Apps) chứa tool tra cứu tin tức doanh nghiệp.
MCP_URL = "https://mcp-server-7474647713604067.aws.databricksapps.com/mcp"

# Tên tool trên MCP server.
MCP_TOOL_NAME = "business_news"

# Số bài báo mặc định trả về.
DEFAULT_NUM_RESULTS = 5


@lru_cache(maxsize=1)
def _get_workspace_client() -> WorkspaceClient:
    """WorkspaceClient dùng chung để tạo header xác thực cho MCP (OAuth).

    - Trên Databricks Apps: dùng OAuth M2M; SDK tự đọc DATABRICKS_HOST/
      DATABRICKS_CLIENT_ID/DATABRICKS_CLIENT_SECRET (được inject sẵn).
    - Chạy local: nếu thiếu client id/secret thì fallback về auth mặc định của
      Databricks CLI (OAuth U2M sau khi ``databricks auth login``), vì MCP trên
      Databricks Apps yêu cầu OAuth (PAT không dùng được).
    """
    if os.environ.get("DATABRICKS_CLIENT_ID") and os.environ.get(
        "DATABRICKS_CLIENT_SECRET"
    ):
        return WorkspaceClient(auth_type="oauth-m2m")
    return WorkspaceClient()


def _extract_text(result: Any) -> str:
    """Ghép câu trả lời text từ các content block của MCP ``CallToolResult``."""
    return "\n".join(
        block.text for block in result.content or [] if getattr(block, "text", None)
    )


async def _call_mcp_tool(question: str, num_results: int = DEFAULT_NUM_RESULTS) -> str:
    """Gọi tool ``business_news`` trên MCP server (xác thực OAuth M2M).

    ``num_results`` quyết định số bài báo trả về.
    """
    headers = _get_workspace_client().config.authenticate()
    http_client = create_mcp_http_client(headers=headers)

    arguments: dict[str, Any] = {"question": question, "num_results": num_results}

    async with http_client, streamable_http_client(
        MCP_URL, http_client=http_client
    ) as (read, write):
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


def business_news(question: str, num_results: int = DEFAULT_NUM_RESULTS) -> str:
    """Tra cứu tin tức liên quan tới một doanh nghiệp / mã cổ phiếu.

    Dùng khi người dùng hỏi tin tức, sự kiện, bài báo về một doanh nghiệp cụ
    thể. Trả về danh sách bài báo khớp nhất kèm các thực thể được nhắc tới.

    Args:
        question: Câu hỏi/nội dung cần tìm tin tức.
        num_results: Số bài báo trả về (mặc định 5).
    """
    return _run_sync(_call_mcp_tool(question, num_results=num_results))


if __name__ == "__main__":
    result = business_news("tin tức về dầu khí và dự án Qatar 10 tỷ USD")
    print(result)
