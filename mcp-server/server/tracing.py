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
import sys
from contextlib import nullcontext
from typing import Any

import mlflow
from fastmcp.server.middleware import Middleware
from mlflow.entities.trace_location import UnityCatalog
from mlflow.tracing import set_tracing_context_from_http_request_headers

from server.utils import header_store

_logger = logging.getLogger(__name__)


def _ensure_debug_logging() -> None:
    """Đảm bảo log của module này LUÔN in ra, không phụ thuộc cấu hình bên ngoài.

    Uvicorn/FastMCP có thể để root logger không có handler hoặc level cao hơn
    WARNING, khiến ``_logger.warning`` bị nuốt. Gắn thẳng handler + level vào
    logger này để log debug luôn hiện trên stderr.
    """
    _logger.setLevel(logging.WARNING)
    _logger.propagate = False
    if not any(isinstance(h, logging.StreamHandler) for h in _logger.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        _logger.addHandler(handler)


_ensure_debug_logging()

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

    experiment = mlflow.set_experiment(
        experiment_name=_setting("MLFLOW_TRACING_EXPERIMENT", DEFAULT_EXPERIMENT_NAME),
        trace_location=UnityCatalog(
            catalog_name=_setting("MLFLOW_TRACING_UC_CATALOG", DEFAULT_UC_CATALOG),
            schema_name=_setting("MLFLOW_TRACING_UC_SCHEMA", DEFAULT_UC_SCHEMA),
            table_prefix=_setting(
                "MLFLOW_TRACING_UC_TABLE_PREFIX", DEFAULT_UC_TABLE_PREFIX
            ),
        ),
    )
    # In experiment thực tế server resolve được để đối chiếu với phía agent: hai
    # bên PHẢI trỏ cùng experiment + cùng UC destination thì trace mới merge.
    _logger.warning(
        "[MLflow tracing] experiment=%s id=%s tracking_uri=%s",
        experiment.name,
        experiment.experiment_id,
        mlflow.get_tracking_uri(),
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


def _meta_trace_headers(context: Any) -> dict[str, Any]:
    """Header trace mà agent gửi trong JSON-RPC ``_meta`` của lời gọi tool.

    MCP client gửi ``traceparent`` song song ở cả HTTP header và ``_meta``; đọc
    ``_meta`` để có bản gốc của agent phòng khi header bị proxy viết lại.
    """
    meta = getattr(context.message, "meta", None)
    if meta is None:
        return {}
    if isinstance(meta, dict):
        data = meta
    elif hasattr(meta, "model_dump"):
        data = meta.model_dump(exclude_none=True)
    else:
        data = {}
    return {
        str(key): value for key, value in data.items() if str(key).startswith("trace")
    }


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
        # Chỉ in header liên quan trace để đối chiếu với agent.
        print(
            "MCP HTTP header traceparent ->",
            {k: v for k, v in headers.items() if k.startswith("trace")},
        )
        agent_trace_headers = _meta_trace_headers(context)
        print("MCP JSON-RPC _meta ->", agent_trace_headers)

        # Proxy Databricks Apps (nephos) ghi đè `traceparent` bằng span của chính
        # nó và lưu bản gốc của agent vào `x-databricks-original-traceparent`.
        # Ưu tiên bản gốc để span tool treo đúng dưới span agent; ghi đè lại vào
        # dict vì `set_tracing_context_from_http_request_headers` tự đọc key
        # `traceparent` bên trong headers.
        traceparent = (
            headers.get("x-databricks-original-traceparent")
            or headers.get("traceparent")
        )
        print(
            "MCP traceparent match -> code=%r agent=%r khop=%s"
            % (
                traceparent,
                agent_trace_headers.get("traceparent"),
                traceparent == agent_trace_headers.get("traceparent"),
            )
        )
        if traceparent:
            headers = {**headers, "traceparent": traceparent}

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
            span.set_inputs(context.message.arguments or {})
            try:
                result = await call_next(context)
            except Exception as exc:
                span.set_attributes({"error": True, "error.message": str(exc)})
                raise
            span.set_outputs(_tool_outputs(result))
            return result
