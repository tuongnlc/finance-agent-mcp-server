# Hướng dẫn thêm Tool mới cho MCP Server

Tài liệu này mô tả cách thêm một **tool** mới vào MCP server trong [`mcp-server/`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server).

---

## 1. Nguyên tắc kiến trúc (plugin-style)

Mỗi tool (hoặc nhóm tool) nằm trong **một module riêng** trong thư mục [`server/tools/`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools), và module đó phải:

1. Expose một hàm `def register(mcp_server): ...`
2. Bên trong `register()`, khai báo tool bằng decorator `@mcp_server.tool`

[`tools/__init__.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools/__init__.py) — hàm `load_tools()` — sẽ import và gọi `register()` của từng module.

```
server/tools/
├── __init__.py            # load_tools(): gọi register() của mọi module
├── health.py              # ví dụ tool đơn giản (không tham số)
├── get_current_user.py    # ví dụ tool dùng Databricks SDK + per-user auth
└── <tool_moi>.py          # <<< bạn tạo file mới ở đây
```

> **Không cần sửa** [`server/app.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/app.py). Tool được nạp tự động qua `load_tools(mcp_server)`.

---

## 2. Các bước thêm tool mới

### Bước 1 — Tạo module tool mới

Tạo file, ví dụ `server/tools/get_stock_price.py`.

### Bước 2 — Viết hàm `register(mcp_server)`

```python
"""
get_stock_price tool for the MCP server.

Trả về giá cổ phiếu hiện tại theo mã.
"""

from server import utils  # chỉ cần nếu dùng Databricks SDK


def register(mcp_server):
    """
    Register the get_stock_price tool with the MCP server.

    Args:
        mcp_server: The FastMCP server instance to register the tool with.
    """

    @mcp_server.tool
    def get_stock_price(symbol: str, date: str | None = None) -> dict:
        """
        Lấy giá cổ phiếu theo mã.

        Args:
            symbol: Mã cổ phiếu (ví dụ "AAPL", "VNM").
            date: Ngày cần tra (YYYY-MM-DD). Bỏ trống để lấy giá mới nhất.

        Returns:
            dict: {symbol, price, currency, date}

        Example response:
            {
                "symbol": "AAPL",
                "price": 191.24,
                "currency": "USD",
                "date": "2026-12-16"
            }
        """
        try:
            # ... implementation ...
            return {
                "symbol": symbol.upper(),
                "price": 191.24,
                "currency": "USD",
                "date": date,
            }
        except Exception as e:
            return {"error": str(e), "message": "Failed to get stock price"}
```

**Điểm bắt buộc:**
- Hàm bọc ngoài luôn tên `register(mcp_server)`.
- Tool được khai báo bằng `@mcp_server.tool` **bên trong** `register()`.
- Type hints đầy đủ cho mọi tham số (FastMCP dùng để validate + sinh JSON schema).
- Docstring rõ ràng (AI dùng để quyết định khi nào gọi tool).
- Trả về `dict` / Pydantic model, không trả plain string.
- Bọc try/except với các call bên ngoài (Databricks SDK, HTTP…) và trả dict lỗi thay vì crash.

### Bước 3 — Đăng ký module trong `load_tools()`

Mở [`tools/__init__.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools/__init__.py), thêm import và gọi `register()`:

```python
from server.tools import get_current_user, get_stock_price, health


def load_tools(mcp_server):
    health.register(mcp_server)
    get_current_user.register(mcp_server)
    get_stock_price.register(mcp_server)   # <<< thêm dòng này

    """
    TODO: Add more tools as necessary
    """
```

> Quên bước này thì tool sẽ **không xuất hiện** — dù file đã viết xong.

### Bước 4 — (Tùy chọn) Dùng Databricks SDK trong tool

Nếu tool cần gọi Databricks API, dùng các helper trong [`server/utils.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/utils.py):

- `utils.get_workspace_client()` → client chạy dưới **service principal** của app (khi deploy) hoặc auth dev (khi local).
- `utils.get_user_authenticated_workspace_client()` → client chạy dưới **danh nghĩa user cuối** (đọc token từ header `x-forwarded-access-token` do proxy Databricks Apps thêm vào).

```python
from server import utils


def register(mcp_server):
    @mcp_server.tool
    def list_clusters() -> dict:
        """List các Databricks cluster."""
        try:
            w = utils.get_workspace_client()      # hoặc get_user_authenticated_workspace_client()
            clusters = w.clusters.list()
            return {"clusters": [c.cluster_name for c in clusters]}
        except Exception as e:
            return {"error": str(e), "message": "Failed to list clusters"}
```

Xem [`get_current_user.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools/get_current_user.py) làm ví dụ thật cho per-user auth.

### Bước 5 — Test local

```bash
cd mcp-server

# Chạy server (mặc định cổng 8000)
uv run custom-mcp-server
# hoặc scripts/dev/start_server.sh
# hoặc đổi cổng: uv run custom-mcp-server --port 8080
```

Kiểm tra nhanh tool đã được đăng ký:

```bash
curl http://localhost:8000/tools
# -> JSON: [{name: "get_stock_price", description: ..., input_schema: ...}, ...]
```

Mở UI tại `http://localhost:8000/` để xem danh sách tool được render (`static/index.js` gọi `/tools`).

### Bước 6 — (Tùy chọn) Test remote & deploy

```bash
# Test trên bản đã deploy, có xác thực user qua OAuth
./scripts/dev/query_remote.sh
```

Deploy lên Databricks Apps qua Git (nhớ đúng `--git-source-code-path mcp-server`):

```bash
databricks apps update <app-name> \
  --git-url https://github.com/tuongnlc/finance-agent-mcp-server \
  --git-provider gitHub \
  --git-branch main \
  --git-source-code-path mcp-server

databricks apps deploy <app-name>
```

---

## 3. Ví dụ tối thiểu (không tham số)

```python
"""
ping tool for the MCP server.
"""


def register(mcp_server):
    @mcp_server.tool
    def ping() -> dict:
        """Kiểm tra server còn phản hồi không."""
        return {"status": "ok", "message": "pong"}
```

Rồi thêm `ping.register(mcp_server)` vào `load_tools()`.

---

## 4. Quy tắc & lưu ý

| Quy tắc | Chi tiết |
|---|---|
| Không sửa `app.py` | Middleware `capture_headers` là thiết yếu cho per-user auth. Tool nạp qua `load_tools`. |
| Mỗi module một nhóm tool | File riêng trong `server/tools/`, expose `register(mcp_server)`. |
| Type hints bắt buộc | FastMCP dùng để validate input và sinh JSON schema. |
| Docstring bắt buộc | AI/client đọc mô tả để biết khi nào gọi tool. Viết theo Google style (ruff `pydocstyle` convention = google). |
| Trả dữ liệu có cấu trúc | Dùng `dict` hoặc Pydantic model; không trả plain string. |
| Xử lý lỗi | Bọc try/except với call ngoài, trả `{"error": ..., "message": ...}`. |
| Endpoint `/mcp` cố định | Do giao thức MCP quy định; không đổi path này. |
| Format code | Chạy `ruff format` / `ruff check` (line-length 100, target py311). |

---

## 5. Checklist thêm tool mới

- [ ] Tạo file `server/tools/<ten_tool>.py`
- [ ] Viết `def register(mcp_server):` + tool `@mcp_server.tool` với type hints & docstring
- [ ] Thêm import + gọi `<ten_tool>.register(mcp_server)` trong `tools/__init__.py`
- [ ] Test local: `uv run custom-mcp-server` rồi `curl http://localhost:8000/tools`
- [ ] Chạy lint/format: `ruff check . && ruff format .`
- [ ] (Tùy chọn) Test remote: `./scripts/dev/query_remote.sh`
- [ ] Deploy lại lên Databricks Apps nếu cần

---

## 6. Tham chiếu

- Ví dụ tool có sẵn: [`health.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools/health.py), [`get_current_user.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools/get_current_user.py)
- Đăng ký tool: [`tools/__init__.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools/__init__.py)
- Auth helper: [`server/utils.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/utils.py)
- Kiến trúc tổng thể: [`mcp_architetc.MD`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/documents/mcp_architetc.MD)
