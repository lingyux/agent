"""从 JSON 配置文件加载 MCP 服务器实例。

薄封装 pydantic_ai 内置的 load_mcp_servers() 函数，
遵循项目的服务适配器模式，使 MCP 配置加载可测试、可替换。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic_ai.mcp import (
    MCPServerSSE,
    MCPServerStdio,
    MCPServerStreamableHTTP,
    load_mcp_servers,
)

MCPServerList = list[MCPServerStdio | MCPServerStreamableHTTP | MCPServerSSE]


@dataclass(slots=True)
class MCPServerLoader:
    """从 JSON 配置文件加载 MCP 服务器列表的服务适配器。

    Attributes:
        config_path: MCP 配置文件路径（JSON 格式，兼容 pydantic_ai 规范）。
    """

    config_path: str | Path

    def load(self) -> MCPServerList:
        """加载并返回 MCP 服务器实例列表。

        读取 config_path 指向的 JSON 文件，解析其中 mcpServers 配置段，
        返回对应类型的 MCP 服务器实例列表。

        Returns:
            MCP 服务器实例列表；配置为空时返回空列表。

        Raises:
            FileNotFoundError: 配置文件不存在时抛出。
            ValidationError: JSON 格式不合法或不符合 MCP 配置规范时抛出。
        """
        path = Path(self.config_path)
        if not path.exists():
            msg = f"MCP config file not found: {path}"
            raise FileNotFoundError(msg)
        return load_mcp_servers(path)
