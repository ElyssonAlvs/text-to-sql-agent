import sys
import os
import asyncio
from typing import List, Any
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

def get_mcp_server_config():
    return {
        "clinica": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "app.mcp.clinic_server"],
            "env": dict(os.environ),
        }
    }

async def get_clinic_mcp_tools() -> List[BaseTool]:
    """Carrega as ferramentas expostas pelo servidor MCP da clínica médica."""
    client = MultiServerMCPClient(get_mcp_server_config())
    tools = await client.get_tools()
    return tools

async def call_mcp_tool_async(tool_name: str, **kwargs) -> Any:
    """Executa uma ferramenta MCP de forma assíncrona pelo seu nome."""
    client = MultiServerMCPClient(get_mcp_server_config())
    tools = await client.get_tools()
    tool = next((t for t in tools if t.name == tool_name), None)
    if tool:
        return await tool.ainvoke(kwargs)
    return None

def call_mcp_tool_sync(tool_name: str, **kwargs) -> Any:
    """Executa uma ferramenta MCP de forma síncrona pelo seu nome."""
    return asyncio.run(call_mcp_tool_async(tool_name, **kwargs))
