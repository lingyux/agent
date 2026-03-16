"""批量代理系统的共享枚举类型定义。

本模块集中定义了整个系统中各模块共用的枚举类型，包括项目执行状态、
批量执行状态、流式事件来源标识以及流式事件类别。所有枚举均继承自
StrEnum，确保序列化时输出为可读字符串值。
"""

from __future__ import annotations

from enum import StrEnum


class ProjectStatus(StrEnum):
    """单个项目的执行状态枚举。

    用于标识子代理处理单个项目后的最终结果状态。

    Members:
        SUCCESS: 项目处理成功完成
        FAILED: 项目处理失败
        PARTIAL: 项目部分完成（部分步骤成功、部分失败）
    """

    SUCCESS = "success"
    FAILED = "failed"
    PARTIAL = "partial"


class BatchStatus(StrEnum):
    """批量执行的整体状态枚举。

    用于标识一次批量任务中所有项目处理完成后的汇总状态。

    Members:
        SUCCESS: 所有项目均处理成功
        FAILED: 所有项目均处理失败，或发生批量级别的致命错误
        PARTIAL: 部分项目成功、部分项目失败
    """

    SUCCESS = "success"
    FAILED = "failed"
    PARTIAL = "partial"


class StreamSource(StrEnum):
    """允许发布用户可见流式事件的组件标识枚举。

    用于标识每个流式事件的发送来源，便于在事件流中区分
    不同组件产生的事件。

    Members:
        MASTER_AGENT: 主代理（负责批量任务的入口和最终汇总）
        BATCH_TOOL: 批量处理工具（负责确定性循环编排）
        SUBAGENT: 子代理（负责单个项目的处理）
        STARTUP_SCRIPT_ADAPTER: 启动脚本适配器（负责执行外部启动脚本）
    """

    MASTER_AGENT = "master_agent"
    BATCH_TOOL = "batch_tool"
    SUBAGENT = "subagent"
    STARTUP_SCRIPT_ADAPTER = "startup_script_adapter"


class StreamCategory(StrEnum):
    """用户可见的流式事件类别枚举。

    按照 SPEC 9.5 的流式策略，系统对外暴露的事件分为五个类别。

    Members:
        THINKING: 思考摘要——简洁的推理总结，非原始思维链
        TOOL_CALL: 工具调用——工具的启动和完成事件，含结构化元数据
        ANSWER: 回答内容——面向用户的自然语言回答片段或增量更新
        STATUS: 状态通知——批量/项目生命周期的状态变更事件
        ERROR: 错误通知——执行过程中的错误信息事件
    """

    THINKING = "thinking"
    TOOL_CALL = "tool_call"
    ANSWER = "answer"
    STATUS = "status"
    ERROR = "error"
