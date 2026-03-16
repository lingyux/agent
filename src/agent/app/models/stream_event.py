"""执行过程中对外暴露的流式事件模型。

本模块定义了系统向调用方实时推送的单个流式事件数据结构。
每个事件包含唯一标识、来源组件、事件类别、内容以及可选的
工具调用元数据，按发送顺序编号以保证有序性。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from agent.app.models.common import StreamCategory, StreamSource


@dataclass(slots=True)
class StreamEvent:
    """单个有序的、用户可见的流式事件。

    每次 emit 调用会创建一个 StreamEvent 实例，记录事件的来源、
    类别、内容及时间戳。事件按 event_id 中的序号保持有序性。

    Attributes:
        event_id: 事件的全局唯一有序标识符，格式为 "{run_id}:{4位序号}"
        run_id: 所属执行会话的标识符，用于关联同一次批量执行的所有事件
        project_id: 可选的关联项目标识符；批量级事件为 None，项目级事件为具体的 project_id
        source: 事件发送来源组件（master_agent/batch_tool/subagent/startup_script_adapter）
        category: 事件类别（thinking/tool_call/answer/status/error）
        name: 事件的具体名称标识（如 batch_started、answer_delta、project_failed 等）
        content: 可选的事件内容文本，如思考摘要、回答片段或错误消息
        tool_name: 可选的工具名称，仅 tool_call 类别事件使用
        tool_args: 可选的工具调用参数字典，键为参数名（字符串）、值为参数值（任意对象）
        tool_result_summary: 可选的工具执行结果摘要文本
        timestamp: 事件创建的 UTC 时间戳，默认为当前时间
    """

    # 全局唯一有序事件标识符
    event_id: str
    # 所属执行会话标识符
    run_id: str
    # 关联的项目标识符，批量级事件为 None
    project_id: str | None
    # 事件发送来源组件枚举值
    source: StreamSource
    # 事件类别枚举值
    category: StreamCategory
    # 事件的具体名称标识
    name: str
    # 可选的事件内容文本
    content: str | None = None
    # 可选的工具名称（仅 tool_call 类别）
    tool_name: str | None = None
    # 可选的工具调用参数，键为参数名字符串、值为任意对象的字典
    tool_args: dict[str, object] | None = None
    # 可选的工具执行结果摘要
    tool_result_summary: str | None = None
    # 事件创建的 UTC 时间戳
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
