"""从 TOML 配置文件加载并构建运行时 LLM 模型实例。

本模块负责读取 TOML 格式的代理配置文件，解析其中的 [llm] 配置段，
并据此构建 pydantic_ai 所需的 OpenAI 兼容模型实例。配置项包括
API 密钥、服务端点和模型名称。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tomllib

from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider


@dataclass(slots=True)
class AgentModelConfig:
    """主代理和子代理共享的运行时 LLM 配置。

    存储从 TOML 文件中加载的 LLM 连接参数，并提供构建模型实例的方法。
    支持从文件加载配置，也支持直接传参构建（用于测试等场景）。

    Attributes:
        api_key: 可选的 LLM 服务 API 密钥；为 None 时调用 build_model 会报错
        endpoint: 可选的 LLM 服务端点 URL；为 None 时调用 build_model 会报错
        model: 可选的 LLM 模型名称标识（如 "gpt-4o"）；为 None 时调用 build_model 会报错
    """

    # LLM 服务的 API 密钥，用于身份验证
    api_key: str | None = None
    # LLM 服务的端点 URL（OpenAI 兼容接口的基础地址）
    endpoint: str | None = None
    # LLM 模型名称标识
    model: str | None = None

    @classmethod
    def from_file(cls, config_path: str | Path) -> "AgentModelConfig":
        """从 TOML 配置文件加载 LLM 配置。

        读取指定路径的 TOML 文件，提取 [llm] 配置段中的
        api_key、endpoint 和 model 字段。

        Args:
            config_path: TOML 配置文件的路径，可以是字符串或 Path 对象。

        Returns:
            包含已验证配置值的 AgentModelConfig 实例。

        Raises:
            FileNotFoundError: 当配置文件不存在时抛出。
            ValueError: 当配置文件不是有效 TOML 格式，或 [llm] 段缺少必要字段，
                       或字段值不是非空字符串时抛出。
        """
        path = Path(config_path)
        try:
            raw = tomllib.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            msg = f"Agent config file not found: {path}"
            raise FileNotFoundError(msg) from exc
        except tomllib.TOMLDecodeError as exc:
            msg = f"Agent config file is invalid TOML: {path}"
            raise ValueError(msg) from exc

        llm_config = raw.get("llm", {})
        if not isinstance(llm_config, dict):
            msg = "The [llm] section must be a table"
            raise ValueError(msg)

        return cls(
            api_key=_required_string(llm_config.get("api_key"), "llm.api_key"),
            endpoint=_required_string(llm_config.get("endpoint"), "llm.endpoint"),
            model=_required_string(llm_config.get("model"), "llm.model"),
        )

    def build_model(self) -> OpenAIChatModel:
        """根据当前配置构建 OpenAI 兼容的聊天模型实例。

        使用已加载的 API 密钥、端点和模型名称创建 pydantic_ai 的
        OpenAIChatModel 实例，供主代理和子代理使用。

        Returns:
            配置好的 OpenAIChatModel 实例。

        Raises:
            ValueError: 当 api_key、endpoint 或 model 未配置时抛出。
        """
        return OpenAIChatModel(
            self.require_model_name(),
            provider=OpenAIProvider(
                base_url=self.require_endpoint(),
                api_key=self.require_api_key(),
            ),
        )

    def require_api_key(self) -> str:
        """返回已配置的 API 密钥，未配置时抛出明确错误。

        Returns:
            已配置的 API 密钥字符串。

        Raises:
            ValueError: 当 api_key 为 None 或空字符串时抛出。
        """
        if not self.api_key:
            msg = "llm.api_key is required"
            raise ValueError(msg)
        return self.api_key

    def require_endpoint(self) -> str:
        """返回已配置的服务端点 URL，未配置时抛出明确错误。

        Returns:
            已配置的端点 URL 字符串。

        Raises:
            ValueError: 当 endpoint 为 None 或空字符串时抛出。
        """
        if not self.endpoint:
            msg = "llm.endpoint is required"
            raise ValueError(msg)
        return self.endpoint

    def require_model_name(self) -> str:
        """返回已配置的模型名称，未配置时抛出明确错误。

        Returns:
            已配置的模型名称字符串。

        Raises:
            ValueError: 当 model 为 None 或空字符串时抛出。
        """
        if not self.model:
            msg = "llm.model is required"
            raise ValueError(msg)
        return self.model


def _required_string(value: object, field_name: str) -> str:
    """验证配置值为非空字符串。

    Args:
        value: 待验证的配置值，可以是任意类型。
        field_name: 配置字段名称，用于错误消息中标识出错的字段。

    Returns:
        去除首尾空白后的字符串值。

    Raises:
        ValueError: 当值不是字符串类型或为空白字符串时抛出。
    """
    if not isinstance(value, str) or not value.strip():
        msg = f"{field_name} must be a non-empty string"
        raise ValueError(msg)
    return value.strip()
