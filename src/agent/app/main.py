"""批量代理应用的 CLI 入口点。

本模块提供命令行界面，解析用户参数，组装所有组件的依赖关系，
运行主代理执行批量任务，并将最终汇总输出到标准输出。
流式事件通过控制台 sink 实时输出到标准错误流。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from agent.app.agents.master_agent import MasterAgent
from agent.app.agents.subagent import Subagent
from agent.app.models.common import StreamCategory
from agent.app.models.stream_event import StreamEvent
from agent.app.services.agent_model_factory import AgentModelConfig
from agent.app.services.mcp_server_loader import MCPServerList, MCPServerLoader
from agent.app.services.result_store import InMemoryResultStore
from agent.app.services.startup_script_adapter import StartupScriptAdapter
from agent.app.services.stream_event_publisher import StreamEventPublisher
from agent.app.services.summary_composer import SummaryComposer
from agent.app.services.task_json_loader import TaskJsonLoader
from agent.app.tools.batch_processing_tool import BatchProcessingTool

# 各事件类别对应的 ANSI 终端颜色码，用于彩色输出区分不同类型的事件
_COLORS = {
    StreamCategory.THINKING: "\033[36m",   # 青色——思考摘要
    StreamCategory.TOOL_CALL: "\033[33m",  # 黄色——工具调用
    StreamCategory.ANSWER: "\033[32m",     # 绿色——回答内容
    StreamCategory.STATUS: "\033[34m",     # 蓝色——状态通知
    StreamCategory.ERROR: "\033[31m",      # 红色——错误信息
}
# ANSI 颜色重置码
_RESET = "\033[0m"


def _console_sink(event: StreamEvent) -> None:
    """将单个流式事件格式化后实时打印到标准错误流。

    输出格式：[类别] [来源] [项目ID(可选)] 事件名: 内容
    不同类别使用不同 ANSI 颜色高亮显示。工具调用事件会特殊处理，
    展示工具名称及其参数或结果摘要。

    Args:
        event: 待输出的流式事件实例。
    """
    color = _COLORS.get(event.category, "")
    label = event.category.value.upper()
    source = event.source.value

    # 组装输出各部分：[类别] [来源] [项目ID] 事件名: 内容
    parts = [f"{color}[{label}]{_RESET} [{source}]"]
    if event.project_id:
        parts.append(f"[{event.project_id}]")
    parts.append(f"{event.name}:")

    # 工具调用事件特殊格式：展示工具名、参数或结果摘要
    if event.category == StreamCategory.TOOL_CALL and event.tool_name:
        if event.tool_args:
            parts.append(f"{event.tool_name}({event.tool_args})")
        elif event.tool_result_summary:
            parts.append(f"{event.tool_name} -> {event.tool_result_summary}")
        elif event.content:
            parts.append(event.content)
    elif event.content:
        parts.append(event.content)

    # flush=True 确保事件立即输出，不被缓冲延迟
    print(" ".join(parts), file=sys.stderr, flush=True)


def build_master_agent(
    model_config: AgentModelConfig | None = None,
    mcp_servers: MCPServerList | None = None,
) -> MasterAgent:
    """构建默认的应用组件装配，将所有依赖连接到主代理。

    按照模块依赖规则装配各组件：
    Publisher → StartupAdapter / Subagent → BatchTool → MasterAgent

    Args:
        model_config: 可选的 LLM 模型配置；为 None 时使用默认空配置。
        mcp_servers: 可选的 MCP 服务器列表；为 None 时不使用 MCP 工具。

    Returns:
        已装配好所有依赖的 MasterAgent 实例。
    """
    resolved_model_config = model_config or AgentModelConfig()
    # 创建带控制台 sink 的发布器，实现流式事件实时输出
    publisher = StreamEventPublisher(sink=_console_sink)
    batch_tool = BatchProcessingTool(
        startup_adapter=StartupScriptAdapter(publisher=publisher),
        task_loader=TaskJsonLoader(),
        subagent=Subagent(publisher=publisher, model_config=resolved_model_config, mcp_servers=mcp_servers),
        result_store=InMemoryResultStore(),
        publisher=publisher,
    )
    return MasterAgent(
        batch_tool=batch_tool,
        summary_composer=SummaryComposer(),
        publisher=publisher,
        model_config=resolved_model_config,
        mcp_servers=mcp_servers,
    )


def parse_args() -> argparse.Namespace:
    """解析运行单次批量请求的 CLI 参数。

    Returns:
        包含以下属性的 Namespace 对象：
        - startup_command: 启动脚本命令参数列表
        - task_description: 任务描述文本
        - global_rule: 全局规则列表或 None
        - config: TOML 配置文件路径
    """
    parser = argparse.ArgumentParser(description="Run the batch agent workflow.")
    parser.add_argument(
        "--startup-command",
        nargs="+",
        required=True,
        help="Command used to generate the task JSON.",
    )
    parser.add_argument("--task-description", default="Process batch projects", help="Top-level task description.")
    parser.add_argument(
        "--global-rule",
        action="append",
        default=None,
        help="Optional global rule passed to each subagent invocation.",
    )
    parser.add_argument(
        "--config",
        default="src/agent/config/agent.toml",
        help="Path to the agent TOML config file.",
    )
    parser.add_argument(
        "--mcp-config",
        default=None,
        help="Path to the MCP server JSON config file.",
    )
    return parser.parse_args()


def main() -> int:
    """Poetry 调用的 CLI 入口函数。

    流程：解析参数 → 加载配置 → 构建主代理 → 执行批量任务 →
    将最终汇总以 JSON 格式输出到标准输出。

    Returns:
        进程退出码，0 表示成功。
    """
    args = parse_args()
    model_config = AgentModelConfig.from_file(args.config)
    mcp_servers: MCPServerList | None = None
    if args.mcp_config:
        mcp_servers = MCPServerLoader(config_path=args.mcp_config).load()
    master_agent = build_master_agent(model_config=model_config, mcp_servers=mcp_servers)
    result = master_agent.run(
        task_description=args.task_description,
        startup_command=args.startup_command,
        global_rules=args.global_rule,
    )
    # 最终汇总以 JSON 格式输出到 stdout（流式事件已通过 stderr 实时输出）
    print(json.dumps(asdict(result.final_summary), ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
