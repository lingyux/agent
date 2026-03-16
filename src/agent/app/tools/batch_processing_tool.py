"""拥有项目循环的确定性批量处理工具。

本模块定义了批量处理的核心编排器。它由主代理作为工具调用，
负责执行启动脚本、加载任务 JSON、按顺序遍历所有项目并调用子代理、
持久化每个项目的结果，最终返回聚合的批量执行结果。

关键设计：for 循环在此工具中，而非在代理的自由推理中，
确保控制流的确定性和可重现性。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from agent.app.agents.subagent import Subagent
from agent.app.models.batch_result import BatchExecutionResult
from agent.app.models.common import BatchStatus, ProjectStatus, StreamCategory, StreamSource
from agent.app.models.project_item import ProjectItem
from agent.app.models.subagent_io import SubAgentInput, SubAgentOutput
from agent.app.services.result_store import ResultStore
from agent.app.services.startup_script_adapter import StartupScriptAdapter
from agent.app.services.stream_event_publisher import StreamEventPublisher
from agent.app.services.task_json_loader import TaskJsonLoader

# 不可重试的错误类型元组：数据验证类错误重试无意义
_NON_RETRYABLE_ERRORS = (ValueError, TypeError)


@dataclass(slots=True)
class BatchProcessingTool:
    """执行启动脚本、加载项目、按顺序处理并持久化结果的批量编排器。

    职责：
    - 调用启动脚本适配器执行外部脚本
    - 通过任务加载器读取和解析 JSON 文件
    - 校验启动脚本报告的项目数与实际加载数的一致性
    - 拥有并执行所有项目的 for 循环
    - 为每个项目调用子代理进行处理
    - 在项目级别提供重试支持（可配置重试次数）
    - 持久化每个项目的处理结果
    - 发送批量级和项目级状态/错误事件
    - 返回聚合的批量执行结果

    Attributes:
        startup_adapter: 启动脚本适配器实例，执行外部脚本并返回引导数据
        task_loader: 任务 JSON 加载器实例，解析 JSON 文件为项目列表
        subagent: 子代理实例，逐一处理单个项目
        result_store: 结果存储实例，持久化每个项目的处理结果
        publisher: 流式事件发布器实例，发送执行过程中的实时事件
        retry_count: 项目级处理失败时的最大重试次数，默认 0 表示不重试
    """

    # 启动脚本适配器
    startup_adapter: StartupScriptAdapter
    # 任务 JSON 加载器
    task_loader: TaskJsonLoader
    # 单项目子代理
    subagent: Subagent
    # 项目结果持久化存储
    result_store: ResultStore
    # 流式事件发布器
    publisher: StreamEventPublisher
    # 项目级最大重试次数（0 表示不重试）
    retry_count: int = 0

    def run_batch_projects(
        self,
        *,
        startup_command: str | list[str],
        run_id: str,
        global_rules: list[str] | None = None,
    ) -> BatchExecutionResult:
        """同步执行入口，用于没有运行中事件循环的环境。

        Args:
            startup_command: 启动脚本命令，字符串或参数列表格式。
            run_id: 当前执行会话标识符。
            global_rules: 可选的全局规则字符串列表。

        Returns:
            聚合的 BatchExecutionResult 批量执行结果。
        """
        return asyncio.run(
            self.arun_batch_projects(
                startup_command=startup_command,
                run_id=run_id,
                global_rules=global_rules,
            )
        )

    async def arun_batch_projects(
        self,
        *,
        startup_command: str | list[str],
        run_id: str,
        global_rules: list[str] | None = None,
    ) -> BatchExecutionResult:
        """以确定性控制流执行端到端的批量任务。

        完整流程：执行启动脚本 → 加载 JSON → 校验项目数量 →
        逐一处理每个项目 → 持久化结果 → 返回聚合结果。
        启动脚本或 JSON 加载失败时立即返回批量级失败结果。

        Args:
            startup_command: 启动脚本命令，字符串格式会被 shell 拆分，
                           列表格式直接作为子进程参数。
            run_id: 当前执行会话标识符，用于关联流式事件。
            global_rules: 可选的全局规则字符串列表，传递给每个子代理。

        Returns:
            包含所有项目处理结果和统计信息的 BatchExecutionResult。
        """
        # 阶段一：执行启动脚本并加载 JSON（批量级失败会中止整个流程）
        try:
            bootstrap = self.startup_adapter.run(startup_command, run_id)
            projects = self.task_loader.load(bootstrap.json_file_path)
        except Exception as exc:
            error_message = str(exc)
            self.publisher.emit(
                run_id=run_id,
                source=StreamSource.BATCH_TOOL,
                category=StreamCategory.ERROR,
                name="batch_failed",
                content=error_message,
            )
            return BatchExecutionResult(
                total_count=0,
                success_count=0,
                failed_count=0,
                results=[],
                status=BatchStatus.FAILED,
                execution_errors=[error_message],
                stream_session_id=run_id,
            )

        # 校验启动脚本报告的项目数与实际加载数是否一致
        if bootstrap.project_count != len(projects):
            self.publisher.emit(
                run_id=run_id,
                source=StreamSource.BATCH_TOOL,
                category=StreamCategory.STATUS,
                name="project_count_mismatch",
                content=(
                    f"Warning: startup reported {bootstrap.project_count} projects, "
                    f"but {len(projects)} were loaded. Proceeding with loaded projects."
                ),
            )

        self.publisher.emit(
            run_id=run_id,
            source=StreamSource.BATCH_TOOL,
            category=StreamCategory.STATUS,
            name="project_count_loaded",
            content=f"Loaded {len(projects)} projects for processing.",
        )

        success_count = 0
        failed_count = 0

        # 阶段二：确定性 for 循环，逐一处理每个项目
        for project in projects:
            result = await self._process_project(project=project, run_id=run_id, global_rules=global_rules)
            # 立即持久化项目结果
            self.result_store.save(result, metadata={"run_id": run_id})
            # 统计成功/失败计数
            if result.status == ProjectStatus.SUCCESS:
                success_count += 1
            else:
                failed_count += 1

            self.publisher.emit(
                run_id=run_id,
                project_id=project.project_id,
                source=StreamSource.BATCH_TOOL,
                category=StreamCategory.STATUS,
                name="project_completed",
                content=f"Project {project.project_id} finished with status {result.status.value}.",
            )

        # 根据成功/失败计数计算批量整体状态
        status = self._batch_status(total_count=len(projects), success_count=success_count, failed_count=failed_count)
        return BatchExecutionResult(
            total_count=len(projects),
            success_count=success_count,
            failed_count=failed_count,
            results=self.result_store.all_results(),
            status=status,
            execution_errors=[],
            stream_session_id=run_id,
        )

    async def _process_project(
        self,
        *,
        project: ProjectItem,
        run_id: str,
        global_rules: list[str] | None,
    ) -> SubAgentOutput:
        """处理单个项目，支持可配置的重试机制。

        对于不可重试的错误（ValueError、TypeError）会立即中止重试。
        对于其他异常，会在达到最大重试次数前持续重试。
        所有重试耗尽后，发送项目级错误事件并返回失败结果。

        Args:
            project: 待处理的项目条目。
            run_id: 当前执行会话标识符。
            global_rules: 可选的全局规则字符串列表。

        Returns:
            子代理返回的 SubAgentOutput 结果；所有重试失败时
            返回包含错误信息的失败状态结果。
        """
        # 记录最后一次错误信息，用于重试耗尽后的错误报告
        last_error: str = ""
        # 尝试 retry_count + 1 次（包括首次尝试）
        for attempt in range(self.retry_count + 1):
            try:
                return await self.subagent.aprocess(
                    SubAgentInput(project=project, global_rules=global_rules, run_id=run_id)
                )
            except _NON_RETRYABLE_ERRORS as exc:
                # 数据验证类错误不可重试，立即中止
                last_error = str(exc)
                break
            except Exception as exc:
                last_error = str(exc)
                # 已达到最大重试次数，中止
                if attempt >= self.retry_count:
                    break

        # 所有重试耗尽，发送项目级错误事件
        self.publisher.emit(
            run_id=run_id,
            project_id=project.project_id,
            source=StreamSource.BATCH_TOOL,
            category=StreamCategory.ERROR,
            name="project_execution_error",
            content=last_error,
        )
        # 返回失败状态的结果
        return SubAgentOutput(
            project_id=project.project_id,
            status=ProjectStatus.FAILED,
            summary="Project processing failed.",
            response_text=None,
            artifacts=[],
            error_message=last_error,
            stream_event_count=0,
        )

    @staticmethod
    def _batch_status(*, total_count: int, success_count: int, failed_count: int) -> BatchStatus:
        """根据成功/失败计数计算批量执行的整体状态。

        Args:
            total_count: 待处理的项目总数。
            success_count: 处理成功的项目数量。
            failed_count: 处理失败的项目数量。

        Returns:
            批量整体状态枚举值：
            - SUCCESS: 无项目或全部成功
            - FAILED: 全部失败
            - PARTIAL: 部分成功、部分失败
        """
        if total_count == 0:
            return BatchStatus.SUCCESS
        if failed_count == 0:
            return BatchStatus.SUCCESS
        if success_count == 0:
            return BatchStatus.FAILED
        return BatchStatus.PARTIAL
