"""Tool tra cứu số liệu tài chính doanh nghiệp (business_financial, v1).

Gọi Databricks Genie (AI/BI, chat-mode) để trả lời câu hỏi về số liệu tài
chính doanh nghiệp: Genie tự sinh SQL, chạy trên SQL warehouse rồi trả về câu
trả lời dạng text.

Đây là bản v1 của tool dùng cho node agent trong graph_v2. Tool được đăng ký
theo chuẩn MCP của codebase: module expose ``register(mcp_server)`` và khai báo
tool bằng decorator ``@mcp_server.tool``.
"""

from __future__ import annotations

import os
from typing import Any

from databricks.sdk.errors import OperationFailed

from server import utils

# Genie Agent (AI/BI) "Financial Performance and Market Insights Agent".
# Có thể override qua biến môi trường.
DEFAULT_AGENT_ID = "01f1dff792cd1da3847df69ce530df02"
AGENT_ID_SECRET = "GENIE_BUSINESS_FINANCIAL_AGENT_ID"


def _agent_id() -> str:
    """ID của Genie Agent tra cứu số liệu tài chính doanh nghiệp."""
    return os.environ.get(AGENT_ID_SECRET) or DEFAULT_AGENT_ID


def _describe_message_error(message: Any) -> str:
    """Mô tả lỗi Genie: ưu tiên ``message.error``, fallback về status."""
    if message is None:
        return "không nhận được phản hồi từ Genie"
    error = getattr(message, "error", None)
    if error is None:
        return f"status={getattr(message, 'status', '?')}"
    kind = getattr(error.type, "value", error.type)
    return f"{kind}: {error.error}"


def ask_genie(question: str, conversation_id: str | None = None) -> str:
    """Hỏi Genie (chat-mode) và trả về câu trả lời dạng text.

    ``conversation_id`` bỏ trống -> mở cuộc hội thoại mới; truyền vào -> hỏi
    nối tiếp trong cùng cuộc hội thoại (giữ ngữ cảnh cho câu hỏi follow-up).

    Nếu Genie trả về trạng thái ``FAILED``, raise ``RuntimeError`` kèm chi tiết
    lỗi thật (``message.error``) thay vì để ``OperationFailed`` chung chung.
    """
    # Gọi Genie dưới danh nghĩa user (token user được forward qua header khi
    # chạy trên Databricks App; chạy local thì dùng auth mặc định của user).
    client = utils.get_user_authenticated_workspace_client()
    agent_id = _agent_id()

    # 1. Tạo conversation mới hoặc gửi follow-up vào conversation cũ.
    #    enable_visualization=False: bỏ sinh biểu đồ (không cần và làm chậm).
    if conversation_id is None:
        wait = client.genie.start_conversation(
            space_id=agent_id, content=question, enable_visualization=False
        )
    else:
        wait = client.genie.create_message(
            space_id=agent_id,
            conversation_id=conversation_id,
            content=question,
            enable_visualization=False,
        )

    # 2. Poll tới trạng thái cuối. Genie báo FAILED qua ``status`` còn chi tiết
    # nằm ở ``message.error``; SDK mặc định nuốt chi tiết này khi raise
    # ``OperationFailed`` -> giữ message gần nhất qua ``callback`` để lấy ra.
    last_message: dict[str, Any] = {}

    def _capture(message: Any) -> None:
        last_message["value"] = message

    try:
        msg = wait.result(callback=_capture)
    except OperationFailed as exc:
        detail = _describe_message_error(last_message.get("value"))
        raise RuntimeError(
            f"Genie không trả lời được (space={agent_id}): {detail}"
        ) from exc

    # 3. Ghép câu trả lời text từ các attachment.
    return "\n".join(
        att.text.content
        for att in msg.attachments or []
        if att.text and att.text.content
    )


def register(mcp_server):
    """Register the business_financial tool with the MCP server.

    Args:
        mcp_server: The FastMCP server instance to register the tool with.
    """

    @mcp_server.tool
    def business_financial(
        question: str, conversation_id: str | None = None
    ) -> dict:
        """Tra cứu số liệu tài chính doanh nghiệp (doanh thu, lợi nhuận, ...).

        Dùng khi người dùng hỏi số liệu tài chính của một doanh nghiệp / mã cổ
        phiếu cụ thể. Genie tự sinh SQL và trả về câu trả lời dạng text.

        Args:
            question: Câu hỏi của người dùng về số liệu tài chính doanh nghiệp.
            conversation_id: ID cuộc hội thoại để hỏi nối tiếp; bỏ trống nếu mở
                cuộc hội thoại mới.

        Returns:
            dict: {"answer": str} chứa câu trả lời dạng text, hoặc
                {"error": str, "message": str} nếu gọi Genie thất bại.
        """
        try:
            return {"answer": ask_genie(question, conversation_id=conversation_id)}
        except Exception as e:
            return {
                "error": str(e),
                "message": "Failed to query business financial data",
            }
