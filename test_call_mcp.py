import asyncio
import os
from pathlib import Path

from databricks.sdk import WorkspaceClient
from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

# Nạp biến môi trường từ .env cùng thư mục với script.
# Cần: DATABRICKS_HOST, DATABRICKS_CLIENT_ID, DATABRICKS_CLIENT_SECRET (service principal).
for _line in (Path(__file__).parent / ".env").read_text().splitlines():
    _line = _line.strip()
    if _line and not _line.startswith("#") and "=" in _line:
        _key, _, _value = _line.partition("=")
        os.environ.setdefault(_key.strip(), _value.strip().strip('"').strip("'"))

# MCP server đã deploy trên Databricks Apps.
MCP_URL = "https://mcp-server-7474647713604067.aws.databricksapps.com/mcp"


async def main() -> None:
    # Xác thực tới Databricks Apps bằng service principal (OAuth M2M).
    client = WorkspaceClient(
        host=os.environ["DATABRICKS_HOST"],
        client_id=os.environ["DATABRICKS_CLIENT_ID"],
        client_secret=os.environ["DATABRICKS_CLIENT_SECRET"],
        auth_type="oauth-m2m",
    )
    headers = client.config.authenticate()

    # create_mcp_http_client đã cấu hình sẵn timeout chuẩn của MCP
    http_client = create_mcp_http_client(headers=headers)

    async with http_client, streamable_http_client(MCP_URL, http_client=http_client) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            result = await session.list_tools()
            print("Tools:", [tool.name for tool in result.tools])

            result = await session.call_tool(
                "business_financial", arguments={"question": "Doanh thu cua HPG?"}
            )
            print("business_financial ->", result)


if __name__ == "__main__":
    asyncio.run(main())
