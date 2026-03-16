"""项目级结果的持久化存储抽象与内存实现。

本模块定义了结果存储的协议接口（ResultStore）和默认的内存实现
（InMemoryResultStore），用于在批量处理过程中即时持久化每个项目的
处理结果，并在最终汇总时提供聚合查询。
"""

from __future__ import annotations

from dataclasses import dataclass, field
# Protocol: 结构化子类型协议，用于定义结果存储的抽象接口
from typing import Protocol

from agent.app.models.subagent_io import SubAgentOutput


class ResultStore(Protocol):
    """项目级结果持久化与聚合查询的抽象协议接口。

    定义了所有结果存储实现必须遵循的方法签名，
    支持保存单个项目结果和查询所有已存储结果。
    遵循依赖倒置原则，使批量处理工具不依赖具体存储实现。
    """

    def save(self, result: SubAgentOutput, *, metadata: dict[str, object] | None = None) -> None:
        """持久化一个项目处理结果。

        Args:
            result: 子代理处理完成后返回的结构化结果。
            metadata: 可选的执行元数据字典，键为字符串、值为任意对象，
                     如 {"run_id": "xxx"} 用于关联执行会话。
        """
        ...

    def all_results(self) -> list[SubAgentOutput]:
        """返回所有已存储的项目处理结果。

        Returns:
            所有 SubAgentOutput 实例的列表，按保存顺序排列。
        """
        ...


@dataclass(slots=True)
class StoredResult:
    """已持久化的单个项目结果记录，附带可选的执行元数据。

    将子代理的输出结果与额外的执行上下文信息（如 run_id）
    一起存储，便于后续查询和审计。

    Attributes:
        result: 子代理返回的项目处理结果
        metadata: 执行元数据字典，键为字符串、值为任意对象；默认为空字典
    """

    # 子代理返回的项目处理结果
    result: SubAgentOutput
    # 执行元数据，如 {"run_id": "xxx"}，默认为空字典
    metadata: dict[str, object] = field(default_factory=dict)


class InMemoryResultStore:
    """基于内存的简单结果存储实现，用于首版实现和测试场景。

    将所有项目结果存储在内存列表中，进程结束后数据丢失。
    满足 ResultStore 协议接口，可在未来替换为数据库等持久化实现。
    """

    def __init__(self) -> None:
        """初始化内存存储，创建空的结果列表。"""
        # 已存储的结果记录列表，每个元素为 StoredResult 实例
        self._items: list[StoredResult] = []

    def save(
        self,
        result: SubAgentOutput,
        *,
        metadata: dict[str, object] | None = None,
    ) -> None:
        """在处理完成后立即持久化一个项目结果。

        Args:
            result: 子代理处理完成后返回的结构化结果。
            metadata: 可选的执行元数据字典，键为字符串、值为任意对象；
                     为 None 时存储为空字典。
        """
        self._items.append(StoredResult(result=result, metadata=metadata or {}))

    def all_results(self) -> list[SubAgentOutput]:
        """返回所有已存储的项目处理结果。

        Returns:
            所有 SubAgentOutput 实例的列表，按保存顺序排列。
        """
        return [item.result for item in self._items]
