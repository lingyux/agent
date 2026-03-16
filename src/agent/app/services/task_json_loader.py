"""将原始 JSON 数据转换为类型化项目条目的任务加载器。

本模块负责读取启动脚本生成的任务 JSON 文件，验证其结构，
并将每条记录转换为类型化的 ProjectItem 实例供批量处理使用。
"""

from __future__ import annotations

import json
from pathlib import Path

from agent.app.models.project_item import ProjectItem


class TaskJsonLoader:
    """加载并验证用于批量处理的任务 JSON 文件。

    职责：
    - 读取指定路径的 JSON 文件
    - 验证文件内容为 JSON 数组格式
    - 将每个数组元素转换为类型化的 ProjectItem
    - 对缺失文件或格式错误提供明确的错误信息

    设计要点：
    - 不依赖任何代理模块，仅依赖数据模型
    - 每条记录的字段校验委托给 ProjectItem.from_dict
    """

    def load(self, json_file_path: str) -> list[ProjectItem]:
        """读取任务 JSON 文件并转换为项目条目列表。

        Args:
            json_file_path: 任务 JSON 文件的路径字符串。

        Returns:
            解析后的 ProjectItem 实例列表，按文件中的原始顺序排列。

        Raises:
            FileNotFoundError: 当指定路径的文件不存在时抛出。
            ValueError: 当文件内容不是有效 JSON，或顶层结构不是数组时抛出。
        """
        path = Path(json_file_path)
        # 读取并解析 JSON 文件内容
        try:
            raw_data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            message = f"Task JSON file not found: {json_file_path}"
            raise FileNotFoundError(message) from exc
        except json.JSONDecodeError as exc:
            message = f"Task JSON file is invalid: {json_file_path}"
            raise ValueError(message) from exc

        # 顶层结构必须是数组（项目列表）
        if not isinstance(raw_data, list):
            msg = "Task JSON must be a list of project items"
            raise ValueError(msg)
        # 将每个数组元素委托给 ProjectItem.from_dict 进行校验和转换
        return [ProjectItem.from_dict(item) for item in raw_data]
