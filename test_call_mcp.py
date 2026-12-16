import asyncio
import os

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

# Nạp biến môi trường từ file .env (DATABRICKS_TOKEN)
load_dotenv()

MCP_URL = "https://mcp-server-7474647713604067.aws.databricksapps.com/mcp"


def get_token() -> str:
    token = os.environ.get("DATABRICKS_TOKEN")
    if not token:
        raise RuntimeError("Thiếu DATABRICKS_TOKEN trong file .env")
    return token


async def main() -> None:
    # create_mcp_http_client đã cấu hình sẵn timeout chuẩn của MCP
    http_client = create_mcp_http_client(headers={"Authorization": f"Bearer {get_token()}"})

    async with http_client, streamable_http_client(MCP_URL, http_client=http_client) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            result = await session.list_tools()
            print("Tools:", [tool.name for tool in result.tools])

            result = await session.call_tool("business_financial_v1", arguments={"question": "Doanh thu cua HPG?"})
            print("business_financial_v1 ->", result)


if __name__ == "__main__":
    asyncio.run(main())
