"""Adapter truy vấn Databricks Vector Search (tìm kiếm ngữ nghĩa).

Bọc ``VectorSearchClient`` + ``get_index`` + ``similarity_search`` để phần còn
lại của hệ thống không phụ thuộc trực tiếp vào SDK Databricks.

Client và index được khởi tạo **một lần** (lazy) rồi tái sử dụng, vì
``get_index`` phát sinh control-plane call — không nên gọi lại mỗi request.

Đây là tầng "cổng ra ngoài" (integration): gọi dịch vụ ngoài và raise lỗi; việc
bọc lỗi trả dict thuộc tầng service/tool.
"""

from __future__ import annotations

import os
import threading
from typing import Any

from databricks.vector_search.client import VectorSearchClient

# Endpoint + index Databricks Vector Search.
ENDPOINT = "finance_agent"
INDEX_NAME = "market_news_datamart.newspaper.news_ai_search"

# Biến môi trường chứa thông tin xác thực service principal.
HOST_ENV = "DATABRICKS_HOST"
CLIENT_ID_ENV = "DATABRICKS_CLIENT_ID"
CLIENT_SECRET_ENV = "DATABRICKS_CLIENT_SECRET"

DEFAULT_NUM_RESULTS = 5
DEFAULT_COLUMNS = [
    "newspaper_url",
    "newspaper_summary",
    "publish_date",
    "stocks_mention",
    "person_mention",
    "funds_mention",    
]


class VectorSearchAdapter:
    """Tìm kiếm ngữ nghĩa trên một Databricks Vector Search index.

    Attributes:
        endpoint: Tên endpoint.
        index_name: Tên index.
        num_results: Số kết quả mặc định.
        columns: Các cột mặc định trả về.
    """

    def __init__(
        self,
        endpoint: str = ENDPOINT,
        index_name: str = INDEX_NAME,
        num_results: int = DEFAULT_NUM_RESULTS,
        columns: list[str] | None = None,
    ) -> None:
        self.endpoint = endpoint
        self.index_name = index_name
        self.num_results = num_results
        self.columns = list(columns) if columns is not None else list(DEFAULT_COLUMNS)
        self._index: Any = None
        self._lock = threading.Lock()

    def search(
        self,
        query_text: str,
        query_vector: list[float],
        num_results: int | None = None,
        columns: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Tìm top-k tài liệu bằng hybrid search (keyword + vector).

        ``query_type="HYBRID"`` kết hợp khớp từ khóa (BM25) với độ tương đồng
        vector, nên cần cả ``query_text`` (cho nhánh keyword) lẫn ``query_vector``
        (cho nhánh vector).

        Args:
            query_text: Câu truy vấn dạng text (cho nhánh keyword).
            query_vector: Vector truy vấn (phải đúng số chiều của index).
            num_results: Số kết quả trả về; bỏ trống dùng giá trị mặc định.
            columns: Các cột trả về; bỏ trống dùng giá trị mặc định.

        Returns:
            list[dict]: Mỗi phần tử là một dòng, khóa là tên cột.

        Raises:
            RuntimeError: Khi thiếu thông tin xác thực Databricks.
        """
        result_columns = self.columns if columns is None else list(columns)
        row_count = self.num_results if num_results is None else num_results

        response = self._get_index().similarity_search(
            query_text=query_text,
            query_vector=query_vector,
            query_type="HYBRID",
            num_results=row_count,
            columns=result_columns,
        )
        return _extract_rows(response, result_columns)

    def warm_up(self) -> None:
        """Nạp sẵn client + index để request đầu không phải chờ.

        Gọi ``_get_index()`` ngay từ lúc khởi động để trả trước 2 network call
        (OAuth service principal + control-plane ``get_index``) vốn đang dồn vào
        request đầu tiên.
        """
        self._get_index()

    def _get_index(self) -> Any:
        """Trả về index, khởi tạo lazy một lần (thread-safe)."""
        with self._lock:
            if self._index is None:
                host = os.environ.get(HOST_ENV)
                client_id = os.environ.get(CLIENT_ID_ENV)
                client_secret = os.environ.get(CLIENT_SECRET_ENV)
                if not (host and client_id and client_secret):
                    raise RuntimeError(
                        "Thiếu thông tin xác thực Databricks "
                        f"({HOST_ENV}/{CLIENT_ID_ENV}/{CLIENT_SECRET_ENV})."
                    )
                client = VectorSearchClient(
                    workspace_url=host,
                    service_principal_client_id=client_id,
                    service_principal_client_secret=client_secret,
                )
                self._index = client.get_index(
                    endpoint_name=self.endpoint,
                    index_name=self.index_name,
                )
            return self._index


def _column_names(response: dict[str, Any]) -> list[str]:
    """Lấy danh sách tên cột từ ``manifest`` của response Databricks."""
    manifest = response.get("manifest") or {}
    return [
        column["name"]
        for column in manifest.get("columns", [])
        if isinstance(column, dict) and column.get("name")
    ]


def _extract_rows(response: dict[str, Any], fallback_columns: list[str]) -> list[dict[str, Any]]:
    """Chuyển response thô thành ``list[dict]`` theo tên cột.

    Ưu tiên tên cột trong ``manifest``; nếu thiếu thì dùng ``fallback_columns``
    (chính là các cột đã yêu cầu, đúng thứ tự backend trả về).
    """
    data = (response.get("result") or {}).get("data_array") or []
    columns = _column_names(response) or fallback_columns
    return [dict(zip(columns, row, strict=False)) for row in data]


# Adapter dùng chung: khởi tạo đúng một lần lúc import để không phải tạo lại ở
# mỗi lần gọi. An toàn vì ``VectorSearchAdapter.__init__`` không có side-effect;
# client/index thật được tạo lazy ở lần ``search`` đầu tiên.
_default_adapter = VectorSearchAdapter()


def search(
    query_text: str,
    query_vector: list[float],
    num_results: int | None = None,
    columns: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Tìm top-k tài liệu bằng hybrid search qua adapter dùng chung.

    Tiện cho caller: không cần tự khởi tạo ``VectorSearchAdapter``. Nếu cần cấu
    hình riêng (endpoint/index khác), tạo instance riêng rồi gọi phương thức
    ``search`` của nó.

    Args:
        query_text: Câu truy vấn dạng text (cho nhánh keyword).
        query_vector: Vector truy vấn (phải đúng số chiều của index).
        num_results: Số kết quả trả về; bỏ trống dùng giá trị mặc định.
        columns: Các cột trả về; bỏ trống dùng giá trị mặc định.

    Returns:
        list[dict]: Mỗi phần tử là một dòng, khóa là tên cột.
    """
    return _default_adapter.search(
        query_text,
        query_vector,
        num_results=num_results,
        columns=columns,
    )


def warm_up() -> None:
    """Nạp sẵn client + index qua adapter dùng chung (gọi lúc khởi động)."""
    _default_adapter.warm_up()
