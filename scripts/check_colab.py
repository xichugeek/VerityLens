"""Read billing balance and active runtime count via the configured MCP server."""
import asyncio
import os
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from backend.cloud import configuration, dashboard


async def test():
    with open(os.devnull, "w") as sink:
        async with stdio_client(StdioServerParameters(**configuration()), errlog=sink) as streams:
            async with ClientSession(*streams) as client:
                await client.initialize()
                balance, active = await dashboard(client)
                print(f"{balance:.2f} CU · {active} active")


if __name__ == "__main__":
    asyncio.run(test())
