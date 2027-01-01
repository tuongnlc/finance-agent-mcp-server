"""Nạp sẵn (warm-up) client/index dùng credential tĩnh lúc server khởi động.

Chạy MỘT LẦN trong lifespan của FastAPI (xem ``server/app.py``), trước khi nhận
request, để request đầu tiên không phải chịu độ trễ OAuth service principal +
control-plane call.

Fail-fast: warm-up lỗi thì dừng app ngay (giống ``setup_tracing``), thay vì để
lỗi credential lộ ra muộn ở request đầu tiên.
"""

from __future__ import annotations

from server.integrations import vector_search


def warm_up() -> None:
    """Nạp sẵn Vector Search: OAuth service principal + control-plane call."""
    vector_search.warm_up()
