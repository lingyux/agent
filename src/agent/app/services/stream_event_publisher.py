"""内存中的流式事件发布器，为每个事件分配有序标识符。

本模块提供流式事件的发布与管理功能。所有用户可见的执行事件（思考摘要、
工具调用、回答内容等）通过此发布器统一发送，同时将传输层错误与业务逻辑隔离。
"""

from __future__ import annotations

from dataclasses import dataclass, field
# Callable: 可调用对象类型，此处用于定义事件接收回调函数的签名
from typing import Callable
from uuid import uuid4

from agent.app.models.common import StreamCategory, StreamSource
from agent.app.models.stream_event import StreamEvent

# 流式事件接收器类型别名：接收一个 StreamEvent 参数、无返回值的回调函数，
# 用于将事件实时推送到外部消费者（如终端输出、WebSocket 等）
StreamSink = Callable[[StreamEvent], None]


@dataclass(slots=True)
class StreamSession:
    """单次流式会话的状态容器。

    每次批量执行会创建一个 StreamSession，用于跟踪该次执行中
    产生的所有事件以及传输过程中发生的失败记录。

    Attributes:
        run_id: 本次执行的唯一标识符，用于关联所有相关事件
        events: 本次会话中已发送的事件列表，按发送顺序排列
        emission_failures: 事件推送到外部 sink 时捕获的错误消息列表
        closed: 会话是否已关闭，关闭后不应再发送新事件
    """

    run_id: str
    # 已发送的流式事件有序列表，每个元素为一个 StreamEvent 实例
    events: list[StreamEvent] = field(default_factory=list)
    # sink 推送失败时记录的错误消息列表，每个元素为错误描述字符串
    emission_failures: list[str] = field(default_factory=list)
    # 标记会话是否已关闭
    closed: bool = False


class StreamEventPublisher:
    """有序流式事件发布器，负责发送用户可见的实时执行事件。

    职责：
    - 管理流式会话的生命周期（打开/关闭）
    - 为每个事件分配全局唯一且有序的标识符
    - 将事件记录在内存中并可选地推送给外部消费者
    - 隔离传输层失败，确保 sink 异常不会中断批量处理流程

    设计要点：
    - sink 回调可选，不提供时事件仅存储在内存中
    - sink 推送失败会被捕获并记录，但不影响事件的创建和存储
    - 事件标识符格式为 "{run_id}:{序号:04d}"，保证同一会话内的有序性
    """

    def __init__(self, sink: StreamSink | None = None) -> None:
        """初始化发布器。

        Args:
            sink: 可选的事件接收回调函数，每次 emit 时会被调用以实时推送事件。
                  为 None 时事件仅存储在内存中，不进行实时推送。
        """
        # 外部事件消费者回调，为 None 表示不进行实时推送
        self._sink = sink
        # 以 run_id 为键的会话映射表，存储每个执行会话的状态
        self._sessions: dict[str, StreamSession] = {}
        # 以 run_id 为键的事件计数器，用于生成有序事件 ID
        self._event_counters: dict[str, int] = {}

    def open_stream(self, run_id: str | None = None) -> str:
        """创建新的流式会话并返回其唯一标识符。

        Args:
            run_id: 可选的自定义会话标识符。为 None 时自动生成 UUID。

        Returns:
            会话的唯一标识符字符串，后续所有事件发送都需要使用此标识符。
        """
        session_id = run_id or str(uuid4())
        self._sessions[session_id] = StreamSession(run_id=session_id)
        self._event_counters[session_id] = 0
        return session_id

    def close_stream(self, run_id: str) -> None:
        """将指定的流式会话标记为已关闭。

        Args:
            run_id: 要关闭的会话标识符。

        Raises:
            KeyError: 当 run_id 对应的会话不存在时抛出。
        """
        self._get_session(run_id).closed = True

    def emit(
        self,
        *,
        run_id: str,
        source: StreamSource,
        category: StreamCategory,
        name: str,
        content: str | None = None,
        project_id: str | None = None,
        tool_name: str | None = None,
        tool_args: dict[str, object] | None = None,
        tool_result_summary: str | None = None,
    ) -> StreamEvent:
        """发送并记录一个流式事件，同时确保 sink 错误不会中断执行。

        创建一个带有自增序号的事件，将其追加到会话的事件列表中，
        并在 sink 存在时尝试实时推送。推送失败会被静默捕获并记录。

        Args:
            run_id: 当前执行会话的标识符，用于定位对应的 StreamSession。
            source: 事件来源组件标识（如 master_agent、subagent 等）。
            category: 事件类别（thinking/tool_call/answer/status/error）。
            name: 事件的具体名称（如 batch_started、answer_delta 等）。
            content: 可选的事件内容文本，如思考摘要或回答片段。
            project_id: 可选的项目标识符，用于关联项目级别的事件。
            tool_name: 可选的工具名称，仅 tool_call 类别事件使用。
            tool_args: 可选的工具调用参数字典，键为参数名、值为参数值。
            tool_result_summary: 可选的工具执行结果摘要文本。

        Returns:
            创建并记录的 StreamEvent 实例。

        Raises:
            KeyError: 当 run_id 对应的会话不存在时抛出。
        """
        session = self._get_session(run_id)
        self._event_counters[run_id] += 1
        # 生成有序事件 ID，格式为 "{run_id}:{4位序号}"
        event_id = f"{run_id}:{self._event_counters[run_id]:04d}"
        event = StreamEvent(
            event_id=event_id,
            run_id=run_id,
            project_id=project_id,
            source=source,
            category=category,
            name=name,
            content=content,
            tool_name=tool_name,
            tool_args=tool_args,
            tool_result_summary=tool_result_summary,
        )
        # 将事件追加到会话的有序事件列表中
        session.events.append(event)
        # 如果存在外部 sink，尝试推送事件；推送失败仅记录不中断
        if self._sink is not None:
            try:
                self._sink(event)
            except Exception as exc:  # pragma: no cover - simple defensive path
                session.emission_failures.append(str(exc))
        return event

    def list_events(self, run_id: str) -> list[StreamEvent]:
        """返回指定会话中已发送的所有事件的副本。

        Args:
            run_id: 要查询的会话标识符。

        Returns:
            该会话所有事件的列表副本，按发送顺序排列。

        Raises:
            KeyError: 当 run_id 对应的会话不存在时抛出。
        """
        return list(self._get_session(run_id).events)

    def emission_failures(self, run_id: str) -> list[str]:
        """返回指定会话中 sink 推送失败的错误记录副本。

        Args:
            run_id: 要查询的会话标识符。

        Returns:
            推送失败的错误消息列表副本，每个元素为错误描述字符串。

        Raises:
            KeyError: 当 run_id 对应的会话不存在时抛出。
        """
        return list(self._get_session(run_id).emission_failures)

    def _get_session(self, run_id: str) -> StreamSession:
        """根据 run_id 获取对应的流式会话实例。

        Args:
            run_id: 要查找的会话标识符。

        Returns:
            对应的 StreamSession 实例。

        Raises:
            KeyError: 当 run_id 对应的会话不存在时抛出。
        """
        session = self._sessions.get(run_id)
        if session is None:
            msg = f"Unknown stream session: {run_id}"
            raise KeyError(msg)
        return session
