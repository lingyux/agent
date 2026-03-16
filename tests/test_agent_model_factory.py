"""AgentModelConfig 的单元测试。

测试 TOML 配置文件加载、字段验证以及模型实例构建功能，
确保配置解析和 OpenAI 兼容模型创建行为符合预期。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.app.services.agent_model_factory import AgentModelConfig


def test_from_file_loads_llm_config(tmp_path: Path) -> None:
    """验证 from_file 能正确加载 TOML 文件中的 [llm] 配置段。

    使用包含完整 api_key、endpoint、model 的临时 TOML 文件，
    验证解析后的 AgentModelConfig 各字段值与文件内容一致。

    Args:
        tmp_path: pytest 提供的临时目录路径 fixture。
    """
    config_path = tmp_path / "agent.toml"
    config_path.write_text(
        "\n".join(
            [
                "[llm]",
                'api_key = "test-key"',
                'endpoint = "https://api.deepseek.com"',
                'model = "deepseek-chat"',
            ]
        ),
        encoding="utf-8",
    )

    config = AgentModelConfig.from_file(config_path)

    assert config.api_key == "test-key"
    assert config.endpoint == "https://api.deepseek.com"
    assert config.model == "deepseek-chat"


def test_build_model_uses_toml_values(tmp_path: Path) -> None:
    """验证 build_model 构建的模型实例使用了 TOML 中配置的值。

    加载配置后调用 build_model，检查返回的 OpenAIModel 实例的
    模型名称和提供者基础 URL 是否与配置文件一致。

    Args:
        tmp_path: pytest 提供的临时目录路径 fixture。
    """
    config_path = tmp_path / "agent.toml"
    config_path.write_text(
        "\n".join(
            [
                "[llm]",
                'api_key = "test-key"',
                'endpoint = "https://api.deepseek.com"',
                'model = "deepseek-chat"',
            ]
        ),
        encoding="utf-8",
    )

    config = AgentModelConfig.from_file(config_path)
    model = config.build_model()

    assert model.model_name == "deepseek-chat"
    assert model._provider.base_url == "https://api.deepseek.com"


def test_from_file_requires_new_llm_fields(tmp_path: Path) -> None:
    """验证缺少必要字段时 from_file 会抛出 ValueError。

    提供仅包含 model 字段而缺少 api_key 的 TOML 文件，
    验证会抛出包含明确错误信息的 ValueError 异常。

    Args:
        tmp_path: pytest 提供的临时目录路径 fixture。
    """
    config_path = tmp_path / "agent.toml"
    config_path.write_text("[llm]\nmodel = \"deepseek-chat\"\n", encoding="utf-8")

    with pytest.raises(ValueError, match="llm.api_key must be a non-empty string"):
        AgentModelConfig.from_file(config_path)
