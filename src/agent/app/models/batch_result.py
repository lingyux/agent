"""批量执行结果和最终汇总模型。

本模块定义了批量处理工具返回的结构化结果（BatchExecutionResult）
以及面向用户的最终汇总报告（FinalSummary）。这两个模型将批量执行
的原始数据转换为可供外部消费的标准格式。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agent.app.models.common import BatchStatus
from agent.app.models.subagent_io import SubAgentOutput


@dataclass(slots=True)
class BatchExecutionResult:
    """批量处理工具返回的结构化执行结果。

    包含整个批量执行的统计信息、每个项目的处理结果以及
    执行过程中遇到的批量级错误。此结构由批量处理工具构建，
    传递给主代理用于生成最终汇总。

    Attributes:
        total_count: 本次批量中待处理的项目总数
        success_count: 处理成功的项目数量
        failed_count: 处理失败的项目数量
        results: 所有项目的处理结果列表，每个元素为一个 SubAgentOutput 实例
        status: 批量执行的整体状态（全部成功/全部失败/部分成功）
        execution_errors: 批量级执行错误消息列表（如启动脚本失败、JSON 解析错误等），
                         每个元素为错误描述字符串；项目级错误不在此列表中
        stream_session_id: 可选的流式会话标识符，用于关联查询该次执行的所有流式事件
    """

    # 待处理的项目总数
    total_count: int
    # 处理成功的项目数量
    success_count: int
    # 处理失败的项目数量
    failed_count: int
    # 所有项目的 SubAgentOutput 结果列表
    results: list[SubAgentOutput]
    # 批量执行整体状态枚举值
    status: BatchStatus
    # 批量级错误消息字符串列表（不含项目级错误）
    execution_errors: list[str] = field(default_factory=list)
    # 关联的流式会话标识符，用于查询本次执行的流式事件
    stream_session_id: str | None = None


@dataclass(slots=True)
class FinalSummary:
    """面向用户的批量执行最终汇总报告。

    由汇总组合器从 BatchExecutionResult 转换而来，
    包含人类可读的概览文本和失败项目清单，作为 CLI 的最终输出。

    Attributes:
        batch_status: 批量执行状态的字符串表示（如 "success"、"partial"、"failed"）
        overview: 面向用户的批量执行概览文本，用于最终输出和流式 answer_final 事件
        failed_projects: 处理失败的项目标识符列表，每个元素为 project_id 字符串
        details: 所有项目的详细处理结果列表，与 BatchExecutionResult.results 对应
    """

    # 批量执行状态的字符串表示
    batch_status: str
    # 面向用户的概览文本描述
    overview: str
    # 失败项目的 project_id 字符串列表
    failed_projects: list[str]
    # 所有项目的 SubAgentOutput 详细结果列表
    details: list[SubAgentOutput]
