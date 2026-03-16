"""启动脚本适配器产生的引导结果模型。

本模块定义了外部启动脚本执行后返回的标准化数据结构，
包含任务 JSON 文件路径和预期项目数量，用于引导批量处理流程。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class BootstrapResult:
    """启动脚本的标准化输出结果，用于引导批量执行的初始化。

    启动脚本执行后会输出一段 JSON，经适配器解析后转换为此数据结构。
    批量处理工具依赖此结果来定位任务文件并验证项目数量。

    Attributes:
        json_file_path: 启动脚本生成的任务 JSON 文件的绝对路径
        project_count: 启动脚本报告的预期项目数量，用于与实际加载数量做交叉校验
    """

    # 任务 JSON 文件路径，由启动脚本生成并通过标准输出返回
    json_file_path: str
    # 预期项目数量，用于与 JSON 文件中实际解析出的项目数做一致性检查
    project_count: int

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "BootstrapResult":
        """从字典验证并创建引导结果实例。

        对启动脚本的原始 JSON 输出进行类型和值的校验，
        确保必要字段存在且格式正确后再创建实例。

        Args:
            data: 启动脚本输出的原始字典，键为字符串，值为任意类型。
                  必须包含 "json_file_path"（非空字符串）和
                  "project_count"（非负整数）两个字段。

        Returns:
            校验通过后创建的 BootstrapResult 实例。

        Raises:
            ValueError: 当 json_file_path 不是非空字符串，
                       或 project_count 不是非负整数时抛出。
        """
        json_file_path = data.get("json_file_path")
        project_count = data.get("project_count")
        if not isinstance(json_file_path, str) or not json_file_path.strip():
            msg = "json_file_path must be a non-empty string"
            raise ValueError(msg)
        if not isinstance(project_count, int) or project_count < 0:
            msg = "project_count must be a non-negative integer"
            raise ValueError(msg)
        return cls(json_file_path=json_file_path, project_count=project_count)
