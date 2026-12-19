"""Tool tra cứu tin tức doanh nghiệp (business_news, v1).

Tìm kiếm tin tức/thị trường liên quan tới doanh nghiệp qua Databricks Vector
Search (tìm kiếm ngữ nghĩa): câu hỏi được sinh embedding rồi tra trên index để
trả về các bài báo khớp nhất (URL, quỹ/cổ phiếu/cá nhân được nhắc tới).

Đây là bản v1 của tool dùng cho node agent trong graph_v2. Tool được đăng ký
theo chuẩn MCP của codebase: module expose ``register(mcp_server)`` và khai báo
tool bằng decorator ``@mcp_server.tool``.
"""

from __future__ import annotations

from typing import Any

from server.integrations import embeddings, vector_search

# Số kết quả mặc định trả về nếu người gọi không chỉ định.
DEFAULT_NUM_RESULTS = 5


def search_news(query: str, num_results: int | None = None) -> list[dict[str, Any]]:
    """Tìm tin tức liên quan bằng hybrid search (keyword + vector).

    Luồng gồm 2 bước: sinh embedding cho ``query`` (qua Gemini/LiteLLM) rồi tra
    top-k trên Databricks Vector Search bằng chính câu truy vấn.

    Args:
        query: Câu truy vấn/nội dung cần tìm tin tức.
        num_results: Số kết quả trả về; bỏ trống dùng mặc định của adapter.

    Returns:
        list[dict]: Mỗi phần tử là một bài báo với khóa là tên cột
            (``newspaper_url``, ``funds_mention``, ``stocks_mention``, ...).
    """
    query_vector = embeddings.embed_text(query)
    return vector_search.search(
        query_text=query,
        query_vector=query_vector,
        num_results=num_results,
    )


def register(mcp_server):
    """Register the business_news tool with the MCP server.

    Args:
        mcp_server: The FastMCP server instance to register the tool with.
    """

    @mcp_server.tool
    def business_news(question: str, num_results: int = DEFAULT_NUM_RESULTS) -> dict:
        """Tra cứu tin tức liên quan tới một doanh nghiệp / mã cổ phiếu.

        Dùng khi người dùng hỏi tin tức, sự kiện, bài báo về một doanh nghiệp
        cụ thể. Trả về danh sách bài báo khớp nhất kèm các thực thể được nhắc
        tới (quỹ, cổ phiếu, cá nhân).

        Args:
            question: Câu hỏi/nội dung cần tìm tin tức.
            num_results: Số bài báo trả về (mặc định 5).

        Returns:
            dict: {"results": list[dict]} chứa các bài báo khớp nhất, hoặc
                {"error": str, "message": str} nếu truy vấn thất bại.
        """
        try:
            return {"results": search_news(question, num_results=num_results)}
        except Exception as e:
            return {
                "error": str(e),
                "message": "Failed to query business news",
            }
