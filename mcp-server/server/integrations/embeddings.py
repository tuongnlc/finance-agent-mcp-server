"""Adapter sinh embedding qua LiteLLM (Gemini).

Bọc lời gọi LiteLLM để phần còn lại của hệ thống không phụ thuộc trực tiếp
vào model/key cụ thể. Vector trả về PHẢI khớp số chiều (``DIMENSIONS``) với
index dùng khi truy vấn Databricks Vector Search.

Đây là tầng "cổng ra ngoài" (integration): chỉ gọi dịch vụ ngoài và raise lỗi,
không bắt lỗi để trả dict — việc bọc lỗi thuộc tầng service/tool.

Không cache ở tầng này: input là free text nên cache exact-match gần như không
trúng. Việc caching (nếu cần) nên đặt ở tầng service, trên kết quả search.
"""

from __future__ import annotations

import os

import litellm

# Model embedding mặc định (Gemini qua LiteLLM) và số chiều vector.
# DIMENSIONS phải khớp với index trong Databricks Vector Search.
DEFAULT_MODEL = "gemini/gemini-embedding-2"
DIMENSIONS = 768

# Tên biến môi trường chứa API key của Gemini.
API_KEY_SECRET = "GCP_KEY"


class EmbeddingClient:
    """Sinh embedding qua LiteLLM (Gemini).

    Attributes:
        model: Tên model embedding.
        dimensions: Số chiều vector (phải khớp với index).
    """

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        dimensions: int = DIMENSIONS,
        api_key: str | None = None,
    ) -> None:
        self.model = model
        self.dimensions = dimensions
        self._api_key = api_key

    def embed_text(self, text: str) -> list[float]:
        """Sinh vector embedding cho một đoạn text.

        Args:
            text: Đoạn text cần embedding.

        Returns:
            list[float]: Vector embedding, độ dài bằng ``dimensions``.

        Raises:
            RuntimeError: Khi thiếu ``GCP_KEY`` hoặc LiteLLM gọi thất bại.
        """
        api_key = self._api_key or os.environ.get(API_KEY_SECRET)
        if not api_key:
            raise RuntimeError(f"Thiếu biến môi trường {API_KEY_SECRET} để gọi Gemini.")

        try:
            response = litellm.embedding(
                model=self.model,
                input=[text],
                api_key=api_key,
                dimensions=self.dimensions,
            )
        except Exception as exc:  # LiteLLM ném nhiều loại lỗi khác nhau
            raise RuntimeError(f"Gọi Gemini embedding thất bại: {exc}") from exc

        return response.data[0]["embedding"]


# Instance dùng chung: khởi tạo đúng một lần lúc import để không phải tạo lại ở
# mỗi lần gọi. An toàn vì ``EmbeddingClient.__init__`` không có side-effect;
# env (``GCP_KEY``) vẫn được đọc lúc gọi ``embed_text``.
_default_client = EmbeddingClient()


def embed_text(text: str) -> list[float]:
    """Sinh embedding cho ``text`` bằng instance dùng chung.

    Tiện cho caller: không cần tự khởi tạo ``EmbeddingClient``. Nếu cần cấu
    hình riêng (model/dimensions/api_key), tạo instance ``EmbeddingClient``
    riêng rồi gọi phương thức ``embed_text`` của nó.

    Args:
        text: Đoạn text cần embedding.

    Returns:
        list[float]: Vector embedding, độ dài bằng ``DIMENSIONS``.
    """
    return _default_client.embed_text(text)
