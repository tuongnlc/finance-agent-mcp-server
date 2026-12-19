"""
Tools package for the MCP server.

Each tool group lives in its own module (e.g. health.py) and exposes a
register(mcp_server) function that attaches its tools to the FastMCP instance.

Tools are the core functionality of an MCP server - they are callable functions that
AI assistants and other clients can invoke to perform specific actions.

Each tool should:
- Have a clear, descriptive name
- Include comprehensive docstrings (used by AI to understand when to call the tool)
- Return structured data (typically dict or list)
- Handle errors gracefully
"""

from server.tools import (
    business_financial_v1,
    business_news_v1,
    get_current_user,
    health,
)


def load_tools(mcp_server):
    """
    Register all MCP tools with the server.

    This function is called during server initialization to register all available
    tools with the MCP server instance. Tools are registered using the @mcp_server.tool
    decorator, which makes them available to clients via the MCP protocol.

    Args:
        mcp_server: The FastMCP server instance to register tools with. This is the
                   main server object that handles tool registration and routing.

    Example:
        To add a new tool, create a module (e.g. my_tool.py) exposing a
        register(mcp_server) function and call it here:

        from server.tools import my_tool
        my_tool.register(mcp_server)
    """
    health.register(mcp_server)
    get_current_user.register(mcp_server)
    business_financial_v1.register(mcp_server)
    business_news_v1.register(mcp_server)

    """
    TODO: Add more tools as necessary
    """
