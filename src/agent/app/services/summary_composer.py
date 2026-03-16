"""将结构化批量输出组合为面向调用方的最终汇总。

本模块负责将批量处理工具返回的 BatchExecutionResult 转换为
人类可读的 FinalSummary，包含概览文本、失败项目清单和详细结果。
"""

from __future__ import annotations

from agent.app.models.batch_result import BatchExecutionResult, FinalSummary
from agent.app.models.common import BatchStatus, ProjectStatus


class SummaryComposer:
    """将结构化批量执行结果转换为简洁的最终汇总报告。

    职责：
    - 提取处理失败的项目列表
    - 生成包含成功/失败统计的概览文本
    - 在部分失败时附加失败项目标识
    - 在全部失败时附加批量级错误信息
    - 组装 FinalSummary 数据结构

    设计要点：
    - 不依赖任何代理模块，仅依赖数据模型
    - 纯转换逻辑，无副作用
    """

    def compose(self, batch_result: BatchExecutionResult) -> FinalSummary:
        """根据批量执行结果构建最终汇总报告。

        Args:
            batch_result: 批量处理工具返回的结构化执行结果，
                         包含所有项目的处理结果和统计信息。

        Returns:
            面向用户的 FinalSummary 实例，包含概览文本、
            失败项目列表和所有项目的详细结果。
        """
        # 提取所有处理状态为 FAILED 的项目标识符
        failed_projects = [
            result.project_id
            for result in batch_result.results
            if result.status == ProjectStatus.FAILED
        ]
        # 构建基础概览文本：总数、成功数、失败数
        overview = (
            f"Processed {batch_result.total_count} projects: "
            f"{batch_result.success_count} succeeded, {batch_result.failed_count} failed."
        )
        # 部分失败时追加失败项目标识列表
        if batch_result.status == BatchStatus.PARTIAL and failed_projects:
            overview += f" Failed projects: {', '.join(failed_projects)}."
        # 全部失败时追加批量级错误信息
        if batch_result.status == BatchStatus.FAILED and batch_result.execution_errors:
            overview += f" Batch errors: {'; '.join(batch_result.execution_errors)}."
        return FinalSummary(
            batch_status=batch_result.status.value,
            overview=overview,
            failed_projects=failed_projects,
            details=batch_result.results,
        )
