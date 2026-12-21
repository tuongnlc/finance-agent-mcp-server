"""Khởi tạo MLflow tracing cho MCP server.

Gọi ``setup_tracing()`` MỘT LẦN lúc app khởi động (khi ``server.app`` được
import), trước mọi lời gọi tool.

Khác frontend (Streamlit dùng ``@st.cache_resource`` để chỉ chạy 1 lần), đây là
process server thường nên dùng cờ module-level để đảm bảo idempotent.

Cấu hình đọc từ biến môi trường, fallback về mặc định DÙNG CHUNG với frontend
(cùng experiment + cùng bảng trace trong Unity Catalog) để mọi trace nằm một chỗ.
"""

from __future__ import annotations

import json
import logging
import os
from contextlib import nullcontext
from typing import Any

import mlflow
from fastmcp.server.middleware import Middleware
from mlflow.entities.trace_location import UnityCatalog
from mlflow.tracing import set_tracing_context_from_http_request_headers

from server.utils import header_store

_logger = logging.getLogger(__name__)

# Mặc định dùng chung hạ tầng tracing với frontend; override bằng biến môi trường.
DEFAULT_TRACKING_URI = "databricks"
DEFAULT_REGISTRY_URI = "databricks-uc"
DEFAULT_EXPERIMENT_NAME = "/Users/nguyenlecattuong21@gmail.com/Trace__AI__FloatingChat"
DEFAULT_UC_CATALOG = "tracing_finance_agent"
DEFAULT_UC_SCHEMA = "agent_floating_chat"
DEFAULT_UC_TABLE_PREFIX = "graph_v2"

_configured = False


def _setting(name: str, default: str = "") -> str:
    """Đọc cấu hình: ưu tiên biến môi trường, cuối cùng mặc định."""
    return os.environ.get(name) or default


def setup_tracing() -> None:
    """Bật MLflow tracing cho MCP server (idempotent nhờ cờ module-level).

    - Trỏ tracking/registry sang Databricks.
    - Route trace vào Unity Catalog qua ``trace_location`` (dùng chung bảng với
      frontend). Binding UC chỉ gán được lúc TẠO experiment; nếu experiment đã
      được frontend gắn cùng ``table_prefix`` thì lời gọi này chỉ chọn lại
      experiment hiện có.
    - Không bật autolog: MCP server không dùng litellm/langchain ở tầng tool
      này. Trace của tool được tạo thủ công bằng ``mlflow.start_span``.
    """
    global _configured
    if _configured:
        return

    mlflow.set_tracking_uri(_setting("MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI))
    mlflow.set_registry_uri(_setting("MLFLOW_REGISTRY_URI", DEFAULT_REGISTRY_URI))

    # Warehouse dùng để tạo view/truy vấn trace; set TRƯỚC khi gắn experiment.
    warehouse_id = _setting("MLFLOW_TRACING_SQL_WAREHOUSE_ID")
    if warehouse_id:
        os.environ["MLFLOW_TRACING_SQL_WAREHOUSE_ID"] = warehouse_id

    mlflow.set_experiment(
        experiment_name=_setting("MLFLOW_TRACING_EXPERIMENT", DEFAULT_EXPERIMENT_NAME),
        trace_location=UnityCatalog(
            catalog_name=_setting("MLFLOW_TRACING_UC_CATALOG", DEFAULT_UC_CATALOG),
            schema_name=_setting("MLFLOW_TRACING_UC_SCHEMA", DEFAULT_UC_SCHEMA),
            table_prefix=_setting(
                "MLFLOW_TRACING_UC_TABLE_PREFIX", DEFAULT_UC_TABLE_PREFIX
            ),
        ),
    )
    _configured = True


def _incoming_headers(context: Any) -> dict[str, str]:
    """Header của request MCP hiện tại (key lowercase) để dò ``traceparent``.

    Ưu tiên header đã được middleware ``capture_headers`` lưu vào
    ``header_store``; nếu trống thì đọc thẳng từ request của FastMCP.
    """
    headers = header_store.get({}) or {}
    if not headers:
        request = getattr(
            getattr(context, "fastmcp_context", None), "request_context", None
        )
        headers = getattr(getattr(request, "request", None), "headers", None) or {}
    return {str(key).lower(): str(value) for key, value in headers.items()}


def _tool_outputs(result: Any) -> Any:
    """Rút kết quả tool thành dữ liệu gọn để ghi vào span (không bao giờ raise)."""
    try:
        blocks = getattr(result, "content", None) or []
        texts = [block.text for block in blocks if getattr(block, "text", None)]
        if not texts:
            return None
        joined = "\n".join(texts)
        try:
            return json.loads(joined)
        except ValueError:
            return joined
    except Exception:  # noqa: BLE001 - tracing không được làm hỏng lời gọi tool
        return None


class MlflowTracingMiddleware(Middleware):
    """Ghi mỗi lời gọi tool thành một span MLflow, nối vào trace của process gọi.

    Nếu request MCP tới kèm header ``traceparent`` (client inject bằng
    ``mlflow.tracing.get_tracing_context_headers_for_http_request`` trong lúc
    span của nó đang active), span của tool sẽ là con của span đó -> client và
    server nằm chung một trace (distributed tracing). Không có ``traceparent``
    thì span vẫn được tạo như một trace gốc bình thường.
    """

    async def on_call_tool(self, context, call_next):
        headers = _incoming_headers(context)
        traceparent = headers.get("traceparent")
        # In traceparent nhận được để chẩn đoán distributed tracing. Chỉ log
        # traceparent + số header, KHÔNG log token xác thực. Dùng warning để
        # chắc chắn hiện ra dù root logger đang ở mức WARNING.
        _logger.warning(
            "[MLflow tracing] tool=%s traceparent=%r headers=%d configured=%s",
            context.message.name,
            traceparent,
            len(headers),
            _configured,
        )

        # Tracing chưa cấu hình được (ví dụ init thất bại) -> không tạo span,
        # tránh lỗi log ở mỗi lời gọi tool.
        if not _configured:
            return await call_next(context)

        parent = (
            set_tracing_context_from_http_request_headers(headers)
            if traceparent
            else nullcontext()
        )
        with parent, mlflow.start_span(
            name=f"tool:{context.message.name}", span_type="TOOL"
        ) as span:
            _logger.warning(
                "[MLflow tracing] đã tạo span=%s trace_id=%s",
                span.name,
                span.trace_id,
            )
            span.set_inputs(context.message.arguments or {})
            try:
                result = await call_next(context)
            except Exception as exc:
                span.set_attributes({"error": True, "error.message": str(exc)})
                raise
            span.set_outputs(_tool_outputs(result))
            return result
