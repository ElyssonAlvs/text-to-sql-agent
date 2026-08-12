import sys
import os
import asyncio
from typing import List, Any
from concurrent.futures import ThreadPoolExecutor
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

def _direct_mcp_call(tool_name: str, **kwargs) -> Any:
    """Fallback direto in-memory para invocação das ferramentas MCP da clínica."""
    try:
        from app.mcp.clinic_server import (
            listar_medicos,
            consultar_horarios,
            consultar_precos,
            historico_agendamentos,
            cadastrar_cliente
        )
        mapping = {
            "listar_medicos": listar_medicos,
            "consultar_horarios": consultar_horarios,
            "consultar_precos": consultar_precos,
            "historico_agendamentos": historico_agendamentos,
            "cadastrar_cliente": cadastrar_cliente
        }
        func = mapping.get(tool_name)
        if func:
            return func(**kwargs)
    except Exception as e:
        print(f"⚠️ Erro no fallback direto da ferramenta MCP '{tool_name}': {e}")
    return None

async def get_clinic_mcp_tools() -> List[BaseTool]:
    """Carrega as ferramentas expostas pelo servidor MCP da clínica médica."""
    try:
        client = MultiServerMCPClient(get_mcp_server_config())
        tools = await asyncio.wait_for(client.get_tools(), timeout=3.0)
        return tools
    except Exception as e:
        print(f"Aviso: Não foi possível carregar ferramentas MCP via stdio ({e}).")
        return []

import json

def _parse_mcp_result(res: Any) -> Any:
    if res is None:
        return None
    if isinstance(res, str):
        try:
            return json.loads(res)
        except Exception:
            return res
    if isinstance(res, list):
        if len(res) == 1:
            item = res[0]
            if isinstance(item, dict) and "text" in item:
                try:
                    return json.loads(item["text"])
                except Exception:
                    return item["text"]
            text_val = getattr(item, "text", None) or (item if isinstance(item, str) else None)
            if text_val:
                try:
                    return json.loads(text_val)
                except Exception:
                    return text_val
        return res
    if isinstance(res, dict) and "text" in res:
        try:
            return json.loads(res["text"])
        except Exception:
            return res
    return res

async def call_mcp_tool_async(tool_name: str, **kwargs) -> Any:
    """Executa uma ferramenta MCP de forma assíncrona pelo seu nome com suporte a fallback."""
    try:
        client = MultiServerMCPClient(get_mcp_server_config())
        tools = await asyncio.wait_for(client.get_tools(), timeout=3.0)
        tool = next((t for t in tools if t.name == tool_name), None)
        if tool:
            res = await tool.ainvoke(kwargs)
            if res is not None:
                return _parse_mcp_result(res)
    except Exception as e:
        print(f"[INFO] Chamada MCP stdio para '{tool_name}' não respondeu via stdio. Utilizando fallback in-memory.")

    return _direct_mcp_call(tool_name, **kwargs)

def call_mcp_tool_sync(tool_name: str, **kwargs) -> Any:
    """Executa uma ferramenta MCP de forma síncrona pelo seu nome."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(asyncio.run, call_mcp_tool_async(tool_name, **kwargs))
            res = future.result()
    else:
        res = asyncio.run(call_mcp_tool_async(tool_name, **kwargs))

    if res is None:
        res = _direct_mcp_call(tool_name, **kwargs)
        
    return res

