"""MCPServerLoader 的单元测试。

测试 MCP 配置文件加载、文件不存在处理以及空配置场景，
确保配置解析行为符合预期。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.app.services.mcp_server_loader import MCPServerLoader


def test_load_returns_servers_from_valid_config(tmp_path: Path) -> None:
    """验证有效 JSON 配置能正确加载并返回对应数量的服务器实例。"""
    config = {
        "mcpServers": {
            "test-stdio": {
                "command": "echo",
                "args": ["hello"],
            },
        },
    }
    config_path = tmp_path / "mcp.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    loader = MCPServerLoader(config_path=config_path)
    servers = loader.load()

    assert len(servers) == 1


def test_load_raises_file_not_found_for_missing_config(tmp_path: Path) -> None:
    """验证配置文件不存在时抛出 FileNotFoundError。"""
    loader = MCPServerLoader(config_path=tmp_path / "nonexistent.json")

    with pytest.raises(FileNotFoundError, match="MCP config file not found"):
        loader.load()


def test_load_returns_empty_list_for_empty_mcp_servers(tmp_path: Path) -> None:
    """验证 mcpServers 为空字典时返回空列表。"""
    config = {"mcpServers": {}}
    config_path = tmp_path / "mcp.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    loader = MCPServerLoader(config_path=config_path)
    servers = loader.load()

    assert servers == []
