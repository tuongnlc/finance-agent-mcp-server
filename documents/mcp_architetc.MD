# Kiến trúc MCP Server (Custom MCP Server on Databricks Apps)

Tài liệu này mô tả kiến trúc tổng thể của MCP server hiện tại trong thư mục [`mcp-server/`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server).

---

## 1. Tổng quan

MCP server này cho phép các AI assistant / client (Databricks Assistant, AI Playground, client tự viết) gọi các **tool** thông qua giao thức **MCP (Model Context Protocol)**.

- **Ngôn ngữ / Runtime**: Python `>= 3.11`
- **Thư viện build MCP**: [`fastmcp`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/pyproject.toml) (dependency `fastmcp>=2.12.5`, đang cài là `4.2.10`)
- **Web framework**: **FastAPI** (kèm `uvicorn` làm ASGI server)
- **Transport**: **Streamable HTTP**, chạy ở chế độ **stateless**
- **Nền tảng deploy**: **Databricks Apps** (deploy qua Git)
- **SDK phụ trợ**: `databricks-sdk` (lấy thông tin user, gọi workspace)

Điểm cốt lõi: server **gộp (combine)** routes của MCP với các route FastAPI tự viết thành **một ứng dụng duy nhất**, được uvicorn phục vụ.

---

## 2. Sơ đồ kiến trúc

```
                     ┌──────────────────────────────────────────────┐
   MCP Client  ────► │            Databricks Apps (proxy)           │
 (Assistant,         │   - login / TLS termination                  │
  AI Playground,     │   - thêm header x-forwarded-access-token     │
  client tự viết)    └───────────────────────┬──────────────────────┘
                                             │ HTTP
                                             ▼
                       ┌─────────────────────────────────────────┐
                       │        uvicorn (server.main:main)        │
                       │        host 0.0.0.0 : 8000               │
                       └────────────────────┬────────────────────┘
                                            ▼
                       ┌─────────────────────────────────────────┐
                       │      combined_app (server.app)           │
                       │  ┌───────────────────────────────────┐  │
                       │  │ capture_headers middleware         │  │
                       │  │ SecurityMiddleware (CSP + origen)  │  │
                       │  └───────────────────────────────────┘  │
                       │                                         │
                       │   routes =                              │
                       │     • MCP routes   (/mcp)      ◄ mcp_app│
                       │     • FastAPI routes (/, /tools, ...)   │
                       └────────────────────┬────────────────────┘
                                            ▼
                       ┌─────────────────────────────────────────┐
                       │      FastMCP "custom-mcp-server"         │
                       │      tools: health, get_current_user     │
                       │      (load_tools → tools/*.register)     │
                       └─────────────────────────────────────────┘
```

---

## 3. Cấu trúc thư mục

```
mcp-server/
├── app.yaml                 # Cấu hình Databricks App (command khởi chạy)
├── manifest.yaml            # Metadata của app template
├── pyproject.toml           # Metadata, dependencies, entry point, cấu hình ruff
├── requirements.txt         # (từ template) danh sách dependency
├── constraints.txt          # Ràng buộc phiên bản
├── uv.lock                  # Lock file của uv
├── README.md / Claude.md
├── scripts/
│   └── dev/                 # Script hỗ trợ dev (start server, sinh OAuth token, query remote)
├── static/
│   ├── index.html           # Landing page (UI)
│   └── index.js             # Script UI: fetch /tools và render danh sách tool
└── server/                  # Mã nguồn chính (package "server")
    ├── main.py              # Entry point: khởi động uvicorn
    ├── app.py               # Tạo FastMCP + gộp routes + middleware
    ├── security.py          # Middleware bảo mật (CSP, chống CSRF/origin)
    ├── utils.py             # Helper: WorkspaceClient, contextvar header
    └── tools/               # Package chứa các tool
        ├── __init__.py      # load_tools(): đăng ký toàn bộ tool
        ├── health.py        # Tool "health"
        └── get_current_user.py  # Tool "get_current_user"
```

---

## 4. Thành phần chi tiết

### 4.1. Entry point — [`server/main.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/main.py)

- Hàm `main()` parse tham số `--port` (mặc định **8000**) và chạy uvicorn với import string `"server.app:combined_app"`, bind `0.0.0.0`.
- Được đăng ký làm console script trong [`pyproject.toml`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/pyproject.toml):

  ```toml
  [project.scripts]
  custom-mcp-server = "server.main:main"
  ```

- [`app.yaml`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/app.yaml) gọi đúng script này:

  ```yaml
  command: ["uv", "run", "custom-mcp-server"]
  ```

### 4.2. Application core — [`server/app.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/app.py)

Đây là trái tim của kiến trúc. Trình tự khởi tạo:

1. **Tạo FastMCP instance**

   ```python
   mcp_server = FastMCP(name="custom-mcp-server")
   ```

2. **Đăng ký tool** — gọi `load_tools(mcp_server)` để attach toàn bộ tool (xem 4.4).

3. **Chuyển MCP sang HTTP app (stateless)**

   ```python
   mcp_app = mcp_server.http_app(stateless_http=True)
   ```

   `stateless_http=True` để mỗi request tự chứa (self-contained), không cần handshake `initialize` + `mcp-session-id` trước. Cần thiết vì một số client (Databricks Assistant) không gửi header `mcp-session-id` → server stateful sẽ trả HTTP 400; đồng thời phù hợp khi app scale ngang nhiều replica.

4. **Tạo FastAPI `app` cho các route tự viết** (xem 4.3). Đặt `docs_url=None, redoc_url=None` vì Swagger/ReDoc dùng inline script bị CSP chặn.

5. **Gộp routes thành `combined_app`**

   ```python
   combined_app = FastAPI(
       title="Combined MCP App",
       routes=[*mcp_app.routes, *app.routes],
       lifespan=mcp_app.lifespan,
       docs_url=None,
       redoc_url=None,
   )
   ```

   → Đây chính là ứng dụng uvicorn serve. MCP routes + route tự viết cùng tồn tại trên một app.

6. **Gắn middleware bảo mật**

   ```python
   combined_app.add_middleware(SecurityMiddleware, origin_checked_paths={"/mcp"})
   ```

   → thêm security headers cho mọi response và kiểm tra `Origin` cho request thay đổi trạng thái + mọi request vào `/mcp`.

7. **Middleware `capture_headers`** — lưu toàn bộ header của request vào `header_store` (contextvar), phục vụ xác thực per-user (xem 4.5).

### 4.3. Các route HTTP bổ sung

| Route | Mô tả |
|---|---|
| `GET /` | Trả `static/index.html` (UI landing page). Nếu file không tồn tại → trả JSON health. |
| `GET /index.js` | Trả `static/index.js` với `media_type="text/javascript"` (tách khỏi HTML để CSP chặn inline script). |
| `GET /tools` | Trả JSON danh sách tool: `{name, description, input_schema}` — dùng cho UI. |
| `/mcp` (do `mcp_app` cung cấp) | Endpoint giao thức MCP (list/call tools…). |

### 4.4. Hệ thống tool — package [`server/tools/`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools)

Kiến trúc **plugin-style**: mỗi tool (hoặc nhóm tool) nằm trong một module riêng, expose hàm `register(mcp_server)` để tự đăng ký.

- [`tools/__init__.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools/__init__.py) — `load_tools(mcp_server)` import và gọi `register()` của từng module:

  ```python
  from server.tools import get_current_user, health

  def load_tools(mcp_server):
      health.register(mcp_server)
      get_current_user.register(mcp_server)
      # TODO: Add more tools as necessary
  ```

- [`tools/health.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools/health.py) — tool `health`, không tham số, trả `{"status": "healthy", "message": ...}`. Dùng để health-check và test kết nối.

- [`tools/get_current_user.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/tools/get_current_user.py) — tool `get_current_user`, trả `{display_name, user_name, active}` của user đang xác thực; bắt exception và trả dict lỗi thay vì crash.

**Cách thêm tool mới**: tạo module mới (ví dụ `my_tool.py`) có `def register(mcp_server): ...` với decorator `@mcp_server.tool`, rồi thêm một dòng `my_tool.register(mcp_server)` vào `load_tools`. Không cần sửa `app.py`.

### 4.5. Xác thực & tiện ích — [`server/utils.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/utils.py)

- `header_store = contextvars.ContextVar("header_store")` — nơi lưu header request; được set bởi middleware `capture_headers` trong `app.py`.
- `get_workspace_client()` — trả `WorkspaceClient()` mặc định (dùng auth của môi trường).
- `get_user_authenticated_workspace_client()`:
  - Nếu **không** chạy trong Databricks App (`DATABRICKS_APP_NAME` không có trong env) → dùng auth mặc định (dev local).
  - Nếu chạy trong Databricks App → đọc token từ header `x-forwarded-access-token` (do proxy Databricks Apps thêm vào), và trả `WorkspaceClient(token=token, auth_type="pat")` → mọi thao tác diễn ra **dưới danh nghĩa user cuối** (per-user auth).

> Luồng: proxy thêm `x-forwarded-access-token` → `capture_headers` lưu vào `header_store` → tool gọi `get_user_authenticated_workspace_client()` để lấy token từ context → WorkspaceClient đóng vai user.

### 4.6. Bảo mật — [`server/security.py`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/server/security.py)

`SecurityMiddleware` là một **ASGI middleware thuần** (không phải BaseHTTPMiddleware), làm 2 việc:

1. **Thêm security headers** cho mọi response HTTP:
   - `Content-Security-Policy` (gồm `frame-ancestors 'none'`, `script-src 'self' https:` …)
   - `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`.

2. **Chặn cross-origin (CSRF)** với các request:
   - method thay đổi trạng thái (`POST/PUT/PATCH/DELETE`), hoặc
   - WebSocket, hoặc
   - path nằm trong `origin_checked_paths` (ở đây là `{"/mcp"}`).

   Quy tắc `Origin`:
   - `None` (không có Origin — client non-browser, ví dụ MCP client) → **cho qua**.
   - `Origin: null` → **luôn chặn**.
   - Origin phải khớp `DATABRICKS_APP_URL` hoặc nằm trong `ALLOWED_ORIGINS` (comma-separated) → cho qua, ngược lại **403 Forbidden**.
   - Khi dev local (không có `DATABRICKS_APP_URL`) → cho phép origin `http://localhost` / `http://127.0.0.1`.

   Header được gắn qua `MutableHeaders.setdefault` nên không ghi đè nếu đã có sẵn.

### 4.7. UI — [`static/index.html`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/static/index.html) + [`static/index.js`](file:///Users/tuongnguyen/Desktop/projects/finance-agent-mcp-server/mcp-server/static/index.js)

- `index.html` là landing page tĩnh (Tailwind + highlight.js).
- `index.js`:
  - đổi nội dung các phần tử `.app-host` thành `https://<host>/mcp`;
  - thay placeholder `databricks-app-url` trong đoạn code mẫu;
  - gọi `fetch('/tools')` → render danh sách tool (tên, mô tả, tham số) vào `#tools-list`.

Vì CSP chỉ cho phép `script-src 'self'`, JS **buộc phải tách riêng** file `index.js` và được serve qua route `/index.js`.

---

## 5. Danh sách tool hiện có

| Tool | Tham số | Trả về |
|---|---|---|
| `health` | — | `{status, message}` |
| `get_current_user` | — | `{display_name, user_name, active}` hoặc `{error, message}` |

---

## 6. Cấu hình & biến môi trường

| Biến | Vai trò |
|---|---|
| `DATABRICKS_APP_NAME` | Nếu tồn tại → xác định đang chạy trong Databricks App (bật luồng per-user auth). |
| `DATABRICKS_APP_URL` | Origin hợp lệ cho kiểm tra CSRF. |
| `ALLOWED_ORIGINS` | Danh sách origin bổ sung (phân tách bằng dấu phẩy). |
| `x-forwarded-access-token` (header) | Token user do proxy Databricks Apps thêm vào; dùng để tạo WorkspaceClient per-user. |

---

## 7. Luồng request điển hình

**A. MCP client gọi tool**

```
MCP Client ──POST /mcp──► combined_app
   │  (initialize / tools/list / tools/call)
   ├─► SecurityMiddleware: thêm security headers; kiểm tra Origin nếu có
   ├─► capture_headers: lưu headers (gồm x-forwarded-access-token) vào header_store
   └─► MCP route → FastMCP → tool function
          └─ (nếu tool cần user) get_user_authenticated_workspace_client()
```

**B. Người dùng mở UI**

```
Browser ──GET /──► combined_app ──► static/index.html
Browser ──GET /index.js──► static/index.js ──fetch('/tools')──► danh sách tool
```

---

## 8. Triển khai (Databricks Apps qua Git)

- Repo: `https://github.com/tuongnlc/finance-agent-mcp-server`, `provider: gitHub`, `branch: main`.
- Mã nguồn app nằm ở subfolder `mcp-server`, nên khi cấu hình/deploy phải trỏ **`--git-source-code-path mcp-server`**; nếu thiếu sẽ khiến app crash lúc khởi động (chạy nhầm file ngoài `mcp-server/`).
- Khi `databricks apps update` cần truyền lại **đầy đủ** `--git-url/--git-provider/--git-branch/--git-source-code-path` (update là replace toàn bộ), rồi mới `databricks apps deploy`.
- Runtime khởi chạy theo `app.yaml`: `uv run custom-mcp-server` (→ `server.main:main`).

---

## 9. Ghi chú thiết kế

- **Stateless HTTP** là lựa chọn có chủ đích để tương thích client không gửi `mcp-session-id` và để scale ngang dễ dàng.
- **Tách routes**: `mcp_app` cung cấp endpoint giao thức `/mcp`; `app` cung cấp UI + `/tools`; `combined_app` gộp cả hai nhưng dùng chung `lifespan` của MCP.
- **Per-user auth** chỉ diễn ra khi chạy trên Databricks App; khi dev local thì dùng auth mặc định của máy.
- **Security by default**: CSP nghiêm (chặn inline script) + kiểm tra Origin trên `/mcp` và các request thay đổi trạng thái.
