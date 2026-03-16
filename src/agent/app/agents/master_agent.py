"""基于 pydantic_ai 实现的顶层主代理。

本模块定义了批量代理系统的统一业务入口。主代理负责初始化流式会话、
触发批量处理工具、从代理消息中提取结构化结果、生成最终汇总，
并在整个生命周期中发送顶层状态和回答事件。

主代理不直接迭代项目，而是通过调用一次批量处理工具来完成所有项目的处理。
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Agent: pydantic_ai 的核心代理类，用于与 LLM 交互
# RunContext: 工具函数中访问依赖项的运行上下文
from pydantic_ai import Agent, RunContext
# ModelMessage: pydantic_ai 的消息基类，用于遍历代理运行的完整消息记录
# ToolReturnPart: 消息中工具返回值部分，用于从消息中提取批量执行结果
from pydantic_ai.messages import ModelMessage, ToolReturnPart

from agent.app.models.batch_result import BatchExecutionResult, FinalSummary
from agent.app.models.common import BatchStatus, StreamCategory, StreamSource
from agent.app.services.agent_model_factory import AgentModelConfig
from agent.app.services.mcp_server_loader import MCPServerList
from agent.app.services.summary_composer import SummaryComposer
from agent.app.services.stream_event_publisher import StreamEventPublisher
from agent.app.tools.batch_processing_tool import BatchProcessingTool


@dataclass(slots=True)
class MasterAgentDeps:
    """传入 pydantic_ai 主代理运行时的依赖项集合。

    包含主代理执行一次批量任务所需的所有上下文信息，
    通过 pydantic_ai 的依赖注入机制传递给工具函数。

    Attributes:
        batch_tool: 批量处理工具实例，负责执行确定性的项目循环
        startup_command: 启动脚本命令，字符串或参数列表格式
        global_rules: 可选的全局规则字符串列表，传递给每个子代理
        task_description: 顶层任务描述文本，用于日志和事件内容
        run_id: 当前执行会话标识符，用于关联流式事件
    """

    # 批量处理工具实例
    batch_tool: BatchProcessingTool
    # 启动脚本命令（字符串会被 shell 拆分，列表直接使用）
    startup_command: str | list[str]
    # 可选的全局规则列表，每个元素为规则字符串
    global_rules: list[str] | None
    # 顶层任务描述文本
    task_description: str
    # 当前执行会话标识符
    run_id: str


@dataclass(slots=True)
class MasterAgentResult:
    """主代理完成一次批量执行后返回的结果。

    聚合了批量处理的结构化结果、面向用户的最终汇总以及流式会话标识。

    Attributes:
        batch_result: 批量处理工具返回的结构化执行结果
        final_summary: 面向用户的最终汇总报告
        run_id: 本次执行的流式会话标识符
    """

    # 批量处理工具返回的结构化结果
    batch_result: BatchExecutionResult
    # 面向用户的最终汇总
    final_summary: FinalSummary
    # 流式会话标识符
    run_id: str


@dataclass(slots=True)
class MasterAgent:
    """基于 pydantic_ai 代理和确定性批量工具的统一业务入口。

    职责：
    - 初始化和关闭流式会话
    - 发送批量级状态事件（batch_started、batch_completed）
    - 调用 pydantic_ai 代理触发批量处理工具
    - 从代理消息记录中提取 BatchExecutionResult
    - 通过汇总组合器生成面向用户的最终报告
    - 发送最终回答事件（answer_final）
    - 在异常时构建失败状态的降级结果

    Attributes:
        batch_tool: 批量处理工具实例
        summary_composer: 汇总组合器实例，将结构化结果转换为可读报告
        publisher: 流式事件发布器实例，管理事件会话和发送
        model_config: LLM 模型配置，默认使用空配置（需要从文件加载）
    """

    # 批量处理工具实例
    batch_tool: BatchProcessingTool
    # 汇总组合器实例
    summary_composer: SummaryComposer
    # 流式事件发布器实例
    publisher: StreamEventPublisher
    # LLM 模型配置，默认为空配置
    model_config: AgentModelConfig = field(default_factory=AgentModelConfig)
    # 可选的 MCP 服务器列表，传递给 Agent toolsets
    mcp_servers: MCPServerList | None = field(default=None)

    def run(
        self,
        *,
        task_description: str,
        startup_command: str | list[str],
        global_rules: list[str] | None = None,
    ) -> MasterAgentResult:
        """执行批量任务并返回结构化结果和最终汇总。

        完整流程：打开流式会话 → 发送 batch_started → 构建并运行代理 →
        提取批量结果 → 生成汇总 → 发送 answer_final 和 batch_completed →
        关闭流式会话 → 返回结果。

        Args:
            task_description: 顶层任务描述文本，传递给代理作为处理指令。
            startup_command: 启动脚本命令，字符串格式会按 shell 语法拆分，
                           列表格式直接作为子进程参数使用。
            global_rules: 可选的全局规则字符串列表，每条规则会传递给
                         所有子代理用于约束处理行为。

        Returns:
            包含 batch_result、final_summary 和 run_id 的 MasterAgentResult。
        """
        # 打开流式会话并获取唯一标识符
        run_id = self.publisher.open_stream()
        self.publisher.emit(
            run_id=run_id,
            source=StreamSource.MASTER_AGENT,
            category=StreamCategory.STATUS,
            name="batch_started",
            content=f"Starting batch execution for task: {task_description}",
        )

        # 批量结果初始为 None，代理执行成功后从消息中提取
        batch_result: BatchExecutionResult | None = None
        # 代理执行错误信息，正常时为 None
        agent_error: str | None = None

        try:
            agent = self._build_agent()
            deps = MasterAgentDeps(
                batch_tool=self.batch_tool,
                startup_command=startup_command,
                global_rules=global_rules,
                task_description=task_description,
                run_id=run_id,
            )
            # 同步运行 pydantic_ai 代理，代理内部会调用 run_batch_projects 工具
            result = agent.run_sync(f"Start batch task: {task_description}", deps=deps)
            # 从代理运行的完整消息记录中提取批量执行结果
            batch_result = self._extract_batch_result(result.all_messages())
        except Exception as exc:
            agent_error = str(exc)
            self.publisher.emit(
                run_id=run_id,
                source=StreamSource.MASTER_AGENT,
                category=StreamCategory.ERROR,
                name="agent_execution_error",
                content=agent_error,
            )

        # 代理执行失败时构建降级的失败结果
        if batch_result is None:
            batch_result = BatchExecutionResult(
                total_count=0,
                success_count=0,
                failed_count=0,
                results=[],
                status=BatchStatus.FAILED,
                execution_errors=[agent_error or "Unknown error during agent execution"],
                stream_session_id=run_id,
            )

        # 通过汇总组合器将结构化结果转换为面向用户的最终报告
        final_summary = self.summary_composer.compose(batch_result)

        # 发送最终回答和批量完成状态事件
        self.publisher.emit(
            run_id=run_id,
            source=StreamSource.MASTER_AGENT,
            category=StreamCategory.ANSWER,
            name="answer_final",
            content=final_summary.overview,
        )
        self.publisher.emit(
            run_id=run_id,
            source=StreamSource.MASTER_AGENT,
            category=StreamCategory.STATUS,
            name="batch_completed",
            content=f"Batch completed with status {batch_result.status.value}.",
        )
        # 关闭流式会话
        self.publisher.close_stream(run_id)
        return MasterAgentResult(batch_result=batch_result, final_summary=final_summary, run_id=run_id)

    def _build_agent(self) -> Agent[MasterAgentDeps, str]:
        """创建主代理的 pydantic_ai Agent 实例并注册批量处理工具。

        构建一个输出类型为字符串的代理，为其注册 run_batch_projects 工具，
        该工具在被代理调用时会执行确定性的批量处理流程。

        Returns:
            配置好工具的 pydantic_ai Agent 实例，
            泛型参数为 MasterAgentDeps（依赖类型）和 str（输出类型）。
        """
        model = self.model_config.build_model()
        agent = Agent(
            model,
            deps_type=MasterAgentDeps,
            output_type=str,
            instructions=(
                "You are the master batch agent. Call the deterministic batch tool once, "
                "then confirm that batch processing is complete."
            ),
            name="master_agent",
            toolsets=self.mcp_servers or [],
        )

        @agent.tool
        async def run_batch_projects(ctx: RunContext[MasterAgentDeps]) -> BatchExecutionResult:
            """执行确定性批量循环并返回结构化结果。

            此工具由 pydantic_ai 代理自动调用，通过依赖注入的上下文
            获取批量处理工具实例，并委托其执行完整的批量处理流程。

            Args:
                ctx: pydantic_ai 运行上下文，包含 MasterAgentDeps 依赖项。

            Returns:
                批量处理工具返回的 BatchExecutionResult。
            """
            batch_result = await ctx.deps.batch_tool.arun_batch_projects(
                startup_command=ctx.deps.startup_command,
                run_id=ctx.deps.run_id,
                global_rules=ctx.deps.global_rules,
            )
            return batch_result

        return agent

    @staticmethod
    def _extract_batch_result(messages: list[ModelMessage]) -> BatchExecutionResult:
        """从代理消息记录中提取批量处理工具返回的执行结果。

        反向遍历代理运行的完整消息列表，查找 run_batch_projects 工具
        的返回值部分（ToolReturnPart），从中提取 BatchExecutionResult。

        Args:
            messages: pydantic_ai 代理运行产生的完整消息列表，
                     每个元素为 ModelMessage 实例，可能包含多个消息部分。

        Returns:
            从工具返回值中提取的 BatchExecutionResult 实例。

        Raises:
            TypeError: 当工具返回值不是 BatchExecutionResult 类型时抛出。
            RuntimeError: 当消息记录中未找到 run_batch_projects 的工具返回值时抛出。
        """
        # 反向遍历以快速找到最近的工具返回值
        for message in reversed(messages):
            for part in getattr(message, "parts", []):
                if isinstance(part, ToolReturnPart) and part.tool_name == "run_batch_projects":
                    content = part.content
                    if not isinstance(content, BatchExecutionResult):
                        msg = "Expected BatchExecutionResult from tool return"
                        raise TypeError(msg)
                    return content
        msg = "Batch result not found in agent messages"
        raise RuntimeError(msg)
