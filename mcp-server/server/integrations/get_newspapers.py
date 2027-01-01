"""Adapter gọi backend API lấy tóm tắt báo (newspaper summaries).

Bọc HTTP call tới endpoint ``/api/market-news/newspaper-summaries/by-date-range``
của backend để phần còn lại của hệ thống không phụ thuộc trực tiếp vào httpx /
URL / cách xác thực cụ thể.

Xác thực bằng **service principal**: mỗi request lấy header OAuth mới từ
``WorkspaceClient`` (chạy dưới service principal của app, hoặc auth dev khi
local) rồi gắn ``Authorization: Bearer ...``.

Client được khởi tạo **một lần** (lazy) rồi tái sử dụng để không phải mở lại
connection pool mỗi request.

Đây là tầng "cổng ra ngoài" (integration): gọi dịch vụ ngoài và raise lỗi; việc
bọc lỗi trả dict thuộc tầng service/tool.
"""

from __future__ import annotations

import os
import threading
from typing import Any

import httpx

from server import utils

# URL gốc của backend API; override qua biến môi trường khi deploy.
BASE_URL_ENV = "BACKEND_API_URL"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"

# Đường dẫn lấy tóm tắt báo theo khoảng ngày.
SUMMARIES_PATH = "/api/market-news/newspaper-summaries/by-date-range"

DEFAULT_LIMIT = 50
DEFAULT_TIMEOUT = 30.0


class NewspaperSummariesClient:
    """Gọi backend API lấy tóm tắt báo theo khoảng ngày.

    Attributes:
        base_url: URL gốc của backend API.
        timeout: Timeout (giây) cho mỗi request.
    """

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.base_url = base_url or os.environ.get(BASE_URL_ENV) or DEFAULT_BASE_URL
        self.timeout = timeout
        self._client: httpx.Client | None = None
        self._lock = threading.Lock()

    def get_summaries_by_date_range(
        self,
        date_from: str,
        date_to: str,
        limit: int = DEFAULT_LIMIT,
    ) -> Any:
        """Lấy tóm tắt báo trong khoảng ngày [``date_from``, ``date_to``].

        Args:
            date_from: Ngày bắt đầu (YYYY-MM-DD).
            date_to: Ngày kết thúc (YYYY-MM-DD).
            limit: Số bản ghi tối đa trả về.

        Returns:
            Dữ liệu JSON backend trả về (thường là ``list[dict]``).

        Raises:
            RuntimeError: Khi request thất bại hoặc backend trả status lỗi.
        """
        params = {"date_from": date_from, "date_to": date_to, "limit": limit}
        try:
            response = self._get_client().get(
                SUMMARIES_PATH,
                params=params,
                headers=self._auth_headers(),
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Gọi backend API tóm tắt báo thất bại: {exc}") from exc
        return response.json()

    def _auth_headers(self) -> dict[str, str]:
        """Header xác thực mới (OAuth service principal) cho từng request.

        Gọi ``authenticate()`` lại mỗi lần vì token có thể hết hạn; WorkspaceClient
        đã được cache nên không phát sinh chi phí OAuth lặp lại.
        """
        return dict(utils.get_workspace_client().config.authenticate())

    def _get_client(self) -> httpx.Client:
        """Trả về httpx client dùng chung, khởi tạo lazy một lần (thread-safe)."""
        with self._lock:
            if self._client is None:
                self._client = httpx.Client(
                    base_url=self.base_url,
                    timeout=self.timeout,
                )
            return self._client


# Client dùng chung: khởi tạo một lần lúc import. An toàn vì ``__init__`` không
# có side-effect; connection pool thật được tạo lazy ở request đầu tiên.
_default_client = NewspaperSummariesClient()


def get_summaries_by_date_range(
    date_from: str,
    date_to: str,
    limit: int = DEFAULT_LIMIT,
) -> Any:
    """Lấy tóm tắt báo theo khoảng ngày qua client dùng chung.

    Tiện cho caller (tool): không cần tự khởi tạo ``NewspaperSummariesClient``.
    Nếu cần cấu hình riêng (base_url/timeout khác), tạo instance riêng rồi gọi
    phương thức ``get_summaries_by_date_range`` của nó.
    """
    return _default_client.get_summaries_by_date_range(date_from, date_to, limit=limit)
