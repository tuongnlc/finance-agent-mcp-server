"""Ví dụ gọi MCP server đã tạo trong src/server.py.

Chạy:  uv run python test_call_mcp.py
"""

import asyncio

from fastmcp import Client

from src.server import mcp


async def main() -> None:
    # Cách 1: kết nối in-memory (nhanh, không cần khởi động tiến trình riêng)
    async with Client(mcp) as client:
        # Liệt kê các tool server cung cấp
        tools = await client.list_tools()
        print("Tools:", [t.name for t in tools])

        # Gọi từng tool
        result = await client.call_tool("add", {"a": 2, "b": 3})
        print("add(2, 3) =", result.data)

        result = await client.call_tool(
            "compound_interest",
            {"principal": 1000, "rate": 0.05, "years": 10},
        )
        print("compound_interest(1000, 5%, 10y) =", round(result.data, 2))

        result = await client.call_tool("hello", {"name": "Trae"})
        print("hello('Trae') =", result.data)


async def main_stdio() -> None:
    # Cách 2: chạy server như một tiến trình con qua stdio (giống client thật)
    server_path = "src/server.py"
    async with Client(server_path) as client:
        result = await client.call_tool("add", {"a": 10, "b": 20})
        print("[stdio] add(10, 20) =", result.data)


if __name__ == "__main__":
    asyncio.run(main())
    # Bỏ comment dòng dưới nếu muốn thử kết nối qua stdio:
    # asyncio.run(main_stdio())
