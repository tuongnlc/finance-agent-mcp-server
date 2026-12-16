"""A minimal MCP server for the finance agent.

Run with:  python -m src.server
"""

from fastmcp import FastMCP

mcp = FastMCP("finance-agent")


@mcp.tool
def add(a: float, b: float) -> float:
    """Add two numbers."""
    return a + b


@mcp.tool
def compound_interest(principal: float, rate: float, years: int) -> float:
    """Compute compound interest.

    Args:
        principal: Initial amount.
        rate: Annual interest rate as a decimal (e.g. 0.05 for 5%).
        years: Number of years.
    """
    return principal * (1 + rate) ** years


@mcp.tool
def hello(name: str = "world") -> str:
    """Greet someone."""
    return f"Hello, {name}!"


if __name__ == "__main__":
    mcp.run()
