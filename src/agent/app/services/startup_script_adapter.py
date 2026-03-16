"""执行外部启动脚本并验证其输出的适配器。

本模块提供批量处理工具与外部启动脚本之间的稳定集成层。
负责执行脚本、捕获标准输出、解析 JSON 结果、验证必要字段，
并通过流式事件发布器发送启动生命周期事件。
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
# split: 将命令字符串按 shell 语法拆分为参数列表
from shlex import split as shell_split

from agent.app.models.bootstrap import BootstrapResult
from agent.app.models.common import StreamCategory, StreamSource
from agent.app.services.stream_event_publisher import StreamEventPublisher


@dataclass(slots=True)
class StartupScriptAdapter:
    """执行外部启动命令并将其 JSON 输出标准化为 BootstrapResult。

    职责：
    - 执行外部脚本命令（支持字符串和列表两种格式）
    - 捕获脚本的标准输出并解析为 JSON
    - 验证输出中的必要字段并转换为类型化的 BootstrapResult
    - 验证生成的任务 JSON 文件确实存在
    - 在脚本执行的各个阶段发送流式状态/错误事件

    Attributes:
        publisher: 流式事件发布器实例，用于发送启动生命周期事件
    """

    # 流式事件发布器，用于发送启动脚本执行过程中的状态和错误事件
    publisher: StreamEventPublisher

    def run(self, command: str | list[str], run_id: str) -> BootstrapResult:
        """运行启动脚本并返回已验证的引导数据。

        完整流程：发送启动开始事件 → 执行脚本 → 解析 JSON 输出 →
        验证字段 → 检查文件存在 → 发送启动完成事件 → 返回结果。
        任何环节失败都会发送对应的错误事件并抛出异常。

        Args:
            command: 启动脚本命令，可以是完整的命令字符串（会按 shell 语法拆分）
                    或已拆分好的参数列表（如 ["python3", "script.py"]）。
            run_id: 当前执行会话的标识符，用于关联流式事件。

        Returns:
            包含任务 JSON 文件路径和项目数量的 BootstrapResult 实例。

        Raises:
            RuntimeError: 当脚本执行失败（进程错误或 OS 错误）时抛出。
            ValueError: 当脚本输出不是有效 JSON 时抛出。
            FileNotFoundError: 当脚本报告的任务 JSON 文件不存在时抛出。
        """
        # 如果命令是字符串，按 shell 语法拆分为参数列表
        argv = shell_split(command) if isinstance(command, str) else command
        self.publisher.emit(
            run_id=run_id,
            source=StreamSource.STARTUP_SCRIPT_ADAPTER,
            category=StreamCategory.STATUS,
            name="startup_started",
            content="Running startup script.",
        )
        # 执行外部脚本，捕获标准输出和标准错误
        try:
            completed = subprocess.run(
                argv,
                check=True,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            message = f"Startup script failed: {exc}"
            self.publisher.emit(
                run_id=run_id,
                source=StreamSource.STARTUP_SCRIPT_ADAPTER,
                category=StreamCategory.ERROR,
                name="startup_failed",
                content=message,
            )
            raise RuntimeError(message) from exc

        # 解析脚本标准输出中的 JSON 内容
        raw_output = completed.stdout.strip()
        try:
            payload = json.loads(raw_output)
        except json.JSONDecodeError as exc:
            message = "Startup script output must be valid JSON."
            self.publisher.emit(
                run_id=run_id,
                source=StreamSource.STARTUP_SCRIPT_ADAPTER,
                category=StreamCategory.ERROR,
                name="startup_invalid_output",
                content=message,
            )
            raise ValueError(message) from exc

        # 将原始字典转换为类型化的 BootstrapResult 并验证字段
        result = BootstrapResult.from_dict(payload)
        # 验证脚本声称生成的任务 JSON 文件确实存在于文件系统中
        if not Path(result.json_file_path).exists():
            message = f"Task JSON file does not exist: {result.json_file_path}"
            self.publisher.emit(
                run_id=run_id,
                source=StreamSource.STARTUP_SCRIPT_ADAPTER,
                category=StreamCategory.ERROR,
                name="startup_missing_json",
                content=message,
            )
            raise FileNotFoundError(message)

        self.publisher.emit(
            run_id=run_id,
            source=StreamSource.STARTUP_SCRIPT_ADAPTER,
            category=StreamCategory.STATUS,
            name="startup_completed",
            content=f"Loaded bootstrap output for {result.project_count} projects.",
        )
        return result
