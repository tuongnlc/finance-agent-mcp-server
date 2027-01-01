"""Tool tra cứu tóm tắt báo theo khoảng ngày (get_newspapers).

Gọi backend API qua adapter ở ``server.integrations.get_newspapers`` để lấy danh
sách tóm tắt báo trong một khoảng ngày.

Tool được đăng ký theo chuẩn MCP của codebase: module expose ``register(mcp_server)``
và khai báo tool bằng decorator ``@mcp_server.tool``.
"""

from __future__ import annotations

from server.integrations.get_newspapers import get_summaries_by_date_range

# Số bản ghi mặc định trả về nếu người gọi không chỉ định.
DEFAULT_LIMIT = 50


def register(mcp_server):
    """Register the get_newspapers tool with the MCP server.

    Args:
        mcp_server: The FastMCP server instance to register the tool with.
    """

    @mcp_server.tool
    def get_newspapers(
        date_from: str,
        date_to: str,
        limit: int = DEFAULT_LIMIT,
    ) -> dict:
        """Lấy tóm tắt báo trong khoảng ngày [``date_from``, ``date_to``].

        Dùng khi người dùng cần tin tức/tóm tắt báo theo một mốc hoặc khoảng thời
        gian cụ thể.

        Args:
            date_from: Ngày bắt đầu (YYYY-MM-DD).
            date_to: Ngày kết thúc (YYYY-MM-DD).
            limit: Số bản ghi tối đa trả về (mặc định 50).

        Returns:
            dict: {"results": ...} chứa dữ liệu tóm tắt báo backend trả về, hoặc
                {"error": str, "message": str} nếu truy vấn thất bại.
        """
        try:
            return {"results": get_summaries_by_date_range(date_from, date_to, limit=limit)}
        except Exception as e:
            return {
                "error": str(e),
                "message": "Failed to get newspaper summaries",
            }
