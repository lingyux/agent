"""子代理的输入输出数据模型。

本模块定义了子代理处理单个项目时的输入契约（SubAgentInput）
和输出契约（SubAgentOutput），确保批量处理工具与子代理之间
的数据交换具有明确的类型约束。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agent.app.models.common import ProjectStatus
from agent.app.models.project_item import ProjectItem


@dataclass(slots=True)
class SubAgentInput:
    """子代理单次执行的输入载荷。

    由批量处理工具在循环中为每个项目构建，传递给子代理进行处理。

    Attributes:
        project: 待处理的项目条目，包含项目标识、名称和业务载荷
        global_rules: 可选的全局规则列表，每个元素为一条规则字符串，
                      应用于所有项目的处理过程；为 None 表示无额外规则
        run_id: 可选的执行会话标识符，用于关联流式事件；
                为 None 表示不进行流式事件关联
    """

    # 待处理的项目条目实例
    project: ProjectItem
    # 可选的全局规则字符串列表，传递给子代理约束其处理行为
    global_rules: list[str] | None = None
    # 当前批量执行的会话标识符，用于流式事件的 run_id 关联
    run_id: str | None = None


@dataclass(slots=True)
class SubAgentOutput:
    """子代理处理单个项目后返回的结构化结果。

    包含项目的处理状态、摘要信息、回答文本以及可能的错误信息，
    由批量处理工具收集并汇总为批量执行结果。

    Attributes:
        project_id: 已处理项目的唯一标识符，与输入的 ProjectItem.project_id 对应
        status: 项目处理的最终状态（成功/失败/部分完成）
        summary: 项目处理结果的简短摘要描述
        response_text: 子代理生成的自然语言回答文本；处理失败时为 None
        artifacts: 处理过程中产生的产物列表，每个元素为产物的字符串描述
        error_message: 处理失败时的错误信息；处理成功时为 None
        stream_event_count: 本次处理过程中发送的流式事件总数
    """

    # 已处理项目的唯一标识符
    project_id: str
    # 项目处理的最终状态枚举值
    status: ProjectStatus
    # 项目处理结果的简短摘要
    summary: str
    # 子代理生成的回答文本，失败时为 None
    response_text: str | None
    # 处理过程中产生的产物字符串列表
    artifacts: list[str] = field(default_factory=list)
    # 处理失败时的错误消息，成功时为 None
    error_message: str | None = None
    # 本次处理中发送的流式事件计数
    stream_event_count: int = 0
