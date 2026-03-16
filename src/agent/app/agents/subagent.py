"""基于 pydantic_ai 实现的单项目子代理。

本模块定义了处理单个项目的子代理。每次调用处理一个项目，
通过 pydantic_ai 代理执行智能推理，同时发送思考、工具调用
和回答等流式事件。子代理严格限定在单项目范围内，
不了解也不参与批量级别的控制流。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

# Agent: pydantic_ai 的核心代理类，用于与 LLM 交互
# RunContext: 工具函数中访问依赖项的运行上下文
from pydantic_ai import Agent, RunContext

from agent.app.models.common import ProjectStatus, StreamCategory, StreamSource
from agent.app.models.project_item import ProjectItem
from agent.app.models.subagent_io import SubAgentInput, SubAgentOutput
from agent.app.services.agent_model_factory import AgentModelConfig
from agent.app.services.mcp_server_loader import MCPServerList
from agent.app.services.stream_event_publisher import StreamEventPublisher


@dataclass(slots=True)
class SubagentDeps:
    """传入 pydantic_ai 子代理运行时的依赖项集合。

    包含子代理处理单个项目所需的所有上下文信息，
    通过 pydantic_ai 的依赖注入机制传递给工具函数。

    Attributes:
        publisher: 流式事件发布器实例，用于发送项目级别的事件
        project: 当前待处理的项目条目
        run_id: 当前执行会话标识符，用于关联流式事件
        global_rules: 可选的全局规则字符串列表，约束子代理的处理行为
    """

    # 流式事件发布器实例
    publisher: StreamEventPublisher
    # 当前待处理的项目条目
    project: ProjectItem
    # 当前执行会话标识符
    run_id: str
    # 可选的全局规则列表
    global_rules: list[str] | None


class Subagent:
    """使用 pydantic_ai 代理逐一处理单个项目。

    职责：
    - 接收单个项目的输入，构建子代理运行上下文
    - 发送思考摘要事件（project_analysis）
    - 运行 pydantic_ai 代理进行智能推理
    - 根据处理结果发送回答或错误事件
    - 统计并记录本次处理产生的流式事件数量

    设计要点：
    - 严格限定在单项目范围内，不了解批量进度
    - 工具函数通过依赖注入获取项目数据和发布器
    - 思考事件为安全摘要，不暴露原始思维链
    """

    def __init__(
        self,
        publisher: StreamEventPublisher,
        model_config: AgentModelConfig | None = None,
        mcp_servers: MCPServerList | None = None,
    ) -> None:
        """初始化子代理。

        Args:
            publisher: 流式事件发布器实例，用于发送项目级事件。
            model_config: 可选的 LLM 模型配置；为 None 时使用默认空配置。
            mcp_servers: 可选的 MCP 服务器列表；为 None 时不使用 MCP 工具。
        """
        # 流式事件发布器
        self.publisher = publisher
        # LLM 模型配置
        self.model_config = model_config or AgentModelConfig()
        # MCP 服务器列表
        self.mcp_servers = mcp_servers

    def process(self, subagent_input: SubAgentInput) -> SubAgentOutput:
        """同步处理入口，用于没有运行中事件循环的环境。

        Args:
            subagent_input: 子代理输入载荷，包含项目、全局规则和会话标识。

        Returns:
            子代理处理后的结构化结果。

        Raises:
            ValueError: 当 subagent_input.run_id 为 None 时抛出。
        """
        return asyncio.run(self.aprocess(subagent_input))

    async def aprocess(self, subagent_input: SubAgentInput) -> SubAgentOutput:
        """异步处理单个项目并返回结构化结果。

        完整流程：验证 run_id → 构建依赖 → 发送思考事件 →
        运行代理 → 根据结果发送回答/错误事件 → 记录事件计数 → 返回结果。

        Args:
            subagent_input: 子代理输入载荷，包含项目、全局规则和会话标识。

        Returns:
            子代理处理后的结构化 SubAgentOutput 结果。

        Raises:
            ValueError: 当 subagent_input.run_id 为 None 时抛出。
        """
        run_id = subagent_input.run_id
        if run_id is None:
            msg = "run_id is required for subagent processing"
            raise ValueError(msg)

        deps = SubagentDeps(
            publisher=self.publisher,
            project=subagent_input.project,
            run_id=run_id,
            global_rules=subagent_input.global_rules,
        )
        # 本次处理中发送的流式事件计数
        event_count = 0

        def emit(category: StreamCategory, name: str, *, content: str | None = None) -> None:
            """发送一个子代理级别的流式事件并递增计数。

            Args:
                category: 事件类别（thinking/tool_call/answer/error）。
                name: 事件的具体名称标识。
                content: 可选的事件内容文本。
            """
            nonlocal event_count
            self.publisher.emit(
                run_id=run_id,
                project_id=subagent_input.project.project_id,
                source=StreamSource.SUBAGENT,
                category=category,
                name=name,
                content=content,
            )
            event_count += 1

        # 发送思考摘要事件：正在分析项目
        emit(
            StreamCategory.THINKING,
            "project_analysis",
            content=f"Analyzing project {subagent_input.project.name}.",
        )
        # 构建并运行 pydantic_ai 代理
        agent = self._build_agent()
        result = await agent.run(
            (
                f"Process project {subagent_input.project.project_id} named "
                f"{subagent_input.project.name}."
            ),
            deps=deps,
        )
        output = result.output
        # 根据处理结果发送回答或错误事件
        if output.status == ProjectStatus.SUCCESS:
            emit(StreamCategory.ANSWER, "answer_delta", content=output.response_text)
        else:
            emit(StreamCategory.ERROR, "project_failed", content=output.error_message)

        # 将流式事件计数记录到输出结果中
        output.stream_event_count = event_count
        return output

    def _build_agent(self) -> Agent[SubagentDeps, SubAgentOutput]:
        """创建受约束的单项目 pydantic_ai 代理实例。

        构建一个输出类型为 SubAgentOutput 的代理，并注册 inspect_payload
        工具用于检查项目载荷数据。

        Returns:
            配置好工具的 pydantic_ai Agent 实例，
            泛型参数为 SubagentDeps（依赖类型）和 SubAgentOutput（输出类型）。
        """
        model = self.model_config.build_model()
        agent = Agent(
            model,
            deps_type=SubagentDeps,
            output_type=SubAgentOutput,
            instructions=(
                "You are a single-project subagent. Stay within one project, call the "
                "inspection tool, and return a structured project result."
            ),
            name="subagent",
            toolsets=self.mcp_servers or [],
        )

        @agent.tool
        async def inspect_payload(ctx: RunContext[SubagentDeps]) -> dict[str, object]:
            """检查单个项目的载荷数据并返回确定性摘要。

            发送工具开始和完成事件，检查载荷中是否包含 should_fail 标志，
            并返回包含项目信息和载荷键列表的检查结果字典。

            Args:
                ctx: pydantic_ai 运行上下文，包含 SubagentDeps 依赖项。

            Returns:
                检查结果字典，键为字符串、值为任意对象，包含：
                - project_id: 项目标识符
                - name: 项目名称
                - payload: 原始载荷字典
                - keys: 载荷键的有序列表
                - should_fail: 是否包含失败标志
            """
            project = ctx.deps.project
            # 发送工具调用开始事件，包含载荷键列表作为工具参数
            ctx.deps.publisher.emit(
                run_id=ctx.deps.run_id,
                project_id=project.project_id,
                source=StreamSource.SUBAGENT,
                category=StreamCategory.TOOL_CALL,
                name="payload_inspection_started",
                content="Inspecting project payload.",
                tool_name="inspect_payload",
                tool_args={"keys": sorted(project.payload.keys())},
            )
            # 检查载荷中是否存在 should_fail 标志
            should_fail = project.payload.get("should_fail") is True
            # 构建检查结果字典
            inspection = {
                "project_id": project.project_id,
                "name": project.name,
                "payload": project.payload,
                "keys": sorted(project.payload.keys()),
                "should_fail": should_fail,
            }
            # 发送工具调用完成事件，包含结果摘要
            ctx.deps.publisher.emit(
                run_id=ctx.deps.run_id,
                project_id=project.project_id,
                source=StreamSource.SUBAGENT,
                category=StreamCategory.TOOL_CALL,
                name="payload_inspection_completed",
                tool_name="inspect_payload",
                tool_result_summary=(
                    "Validation failed due to should_fail flag."
                    if should_fail
                    else "Payload inspection completed."
                ),
            )
            return inspection

        return agent
