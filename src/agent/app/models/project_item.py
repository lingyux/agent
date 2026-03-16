"""从任务 JSON 文件加载的项目条目模型。

本模块定义了单个待处理项目的数据结构。每个项目由唯一标识符、
名称和自由格式的载荷字典组成，由任务 JSON 加载器解析后传递给子代理。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class ProjectItem:
    """单个待处理项目的数据模型，由子代理逐一处理。

    每个 ProjectItem 代表任务 JSON 文件中的一条记录，
    包含项目的身份信息和业务载荷数据。

    Attributes:
        project_id: 项目的唯一标识符，用于结果关联和幂等性检查
        name: 项目的人类可读名称，用于日志和事件输出
        payload: 项目的业务载荷字典，键为字符串、值为任意对象，
                 由子代理在处理过程中解析和使用
    """

    # 项目唯一标识符，在整个批量执行中不可重复
    project_id: str
    # 项目的人类可读名称
    name: str
    # 项目业务载荷，键为字符串、值为任意对象的自由格式字典
    payload: dict[str, object]

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "ProjectItem":
        """从原始字典验证并创建项目条目实例。

        对任务 JSON 中的每条记录进行字段校验，确保必要字段
        存在且格式正确后再创建实例。

        Args:
            data: 任务 JSON 中的单条项目记录字典，键为字符串、值为任意类型。
                  必须包含 "project_id"（非空字符串）、"name"（非空字符串）
                  和 "payload"（字典）三个字段。

        Returns:
            校验通过后创建的 ProjectItem 实例。

        Raises:
            ValueError: 当 project_id 或 name 不是非空字符串，
                       或 payload 不是字典时抛出。
        """
        project_id = data.get("project_id")
        name = data.get("name")
        payload = data.get("payload")
        if not isinstance(project_id, str) or not project_id.strip():
            msg = "project_id must be a non-empty string"
            raise ValueError(msg)
        if not isinstance(name, str) or not name.strip():
            msg = "name must be a non-empty string"
            raise ValueError(msg)
        if not isinstance(payload, dict):
            msg = "payload must be a dictionary"
            raise ValueError(msg)
        return cls(project_id=project_id, name=name, payload=payload)
