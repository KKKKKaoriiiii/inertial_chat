"""惰性聊天事件处理器。

订阅 ON_CHATTER_STEP 和 ON_MESSAGE_SENT 事件，根据聊天流状态
决定是否跳过 Chatter 的当前步骤。

状态机：
- 私聊：永远放行，不追踪状态
- 群聊·惰性态（inertial）：
    - 每次 ON_CHATTER_STEP 计数器 +1
    - 仅当计数器为 delay_multiplier 的倍数时放行
    - 其余 Tick 设置 continue=False 跳过
- 群聊·积极态（active）：
    - 放行所有 Tick
    - 每次 Tick 检查距上次发言时间是否超过长延迟
    - 若超过则切回惰性态
- 收到 ON_MESSAGE_SENT（Bot 主动发言）：
    - 对应聊天流切换为积极态
    - 记录当前时间作为上次发言时间
"""

from __future__ import annotations

import time
from typing import Any

from src.app.plugin_system.base import BaseEventHandler
from src.app.plugin_system.types import EventType
from src.kernel.event.core import EventDecision
from src.kernel.logger import get_logger

logger = get_logger("inertial_chat.handler")

_STATE_INERTIAL = "inertial"
_STATE_ACTIVE = "active"


def _get_tick_interval() -> float:
    """获取系统默认 Tick 间隔。"""
    from src.core.config import get_core_config

    return float(get_core_config().bot.tick_interval)


class InertialChatHandler(BaseEventHandler):
    """惰性聊天事件处理器。

    在群聊中根据 Bot 的参与状态动态调整检查频率：
    - 未参与时：长延迟（每隔 N 个 Tick 才放行一次）
    - 参与后：短延迟（每个 Tick 都放行），直到冷却超时
    """

    handler_name: str = "inertial_chat_handler"
    handler_description: str = "惰性聊天模式：群聊中未参与时降低检查频率，参与后恢复正常"
    weight: int = 10
    intercept_message: bool = False
    init_subscribe: list[EventType | str] = [
        EventType.ON_CHATTER_STEP,
        EventType.ON_MESSAGE_SENT,
    ]

    def __init__(self, plugin: Any) -> None:
        """初始化事件处理器。

        Args:
            plugin: 所属插件实例。
        """
        super().__init__(plugin)
        self._states: dict[str, dict[str, Any]] = {}

    def _get_config(self) -> Any:
        """获取插件配置。"""
        return getattr(self.plugin, "config", None)

    def _get_multiplier(self) -> int:
        """获取惰性延迟倍率。"""
        config = self._get_config()
        if config is not None:
            return int(getattr(config.plugin, "inertial_delay_multiplier", 10))
        return 10

    def _get_active_cooldown_multiplier(self) -> int:
        """获取积极态冷却倍率。"""
        config = self._get_config()
        if config is not None:
            return int(getattr(config.plugin, "active_cooldown_multiplier", 10))
        return 10

    def _get_long_delay(self) -> float:
        """计算长延迟时长（秒）。"""
        return _get_tick_interval() * self._get_multiplier()

    def _get_cooldown_delay(self) -> float:
        """计算积极态冷却时长（秒）。"""
        return _get_tick_interval() * self._get_active_cooldown_multiplier()

    def _ensure_state(self, stream_id: str) -> dict[str, Any]:
        """获取或初始化聊天流的状态条目。"""
        if stream_id not in self._states:
            self._states[stream_id] = {
                "state": _STATE_INERTIAL,
                "last_reply_time": None,
                "skip_count": 0,
            }
            logger.debug(f"stream={stream_id[:8]}, 初始化状态: inertial")
        return self._states[stream_id]

    def _reset_to_active(self, stream_id: str) -> None:
        """将聊天流重置为积极状态。"""
        self._states[stream_id] = {
            "state": _STATE_ACTIVE,
            "last_reply_time": time.time(),
            "skip_count": 0,
        }
        logger.debug(f"stream={stream_id[:8]}, 切换为 active")

    def _reset_to_inertial(self, stream_id: str) -> None:
        """将聊天流重置为惰性状态。"""
        self._states[stream_id] = {
            "state": _STATE_INERTIAL,
            "last_reply_time": None,
            "skip_count": 0,
        }
        logger.debug(f"stream={stream_id[:8]}, 切换为 inertial")

    # ------------------------------------------------------------------
    # 事件入口
    # ------------------------------------------------------------------

    async def execute(
        self, event_name: str, params: dict[str, Any]
    ) -> tuple[EventDecision, dict[str, Any]]:
        """处理事件。

        Args:
            event_name: 事件名称。
            params: 事件参数。

        Returns:
            (EventDecision, 更新后的 params)。
        """
        if event_name == EventType.ON_CHATTER_STEP.value:
            return self._handle_chatter_step(params)
        if event_name == EventType.ON_MESSAGE_SENT.value:
            return self._handle_message_sent(params)
        return EventDecision.PASS, params

    # ------------------------------------------------------------------
    # ON_CHATTER_STEP
    # ------------------------------------------------------------------

    def _handle_chatter_step(
        self, params: dict[str, Any]
    ) -> tuple[EventDecision, dict[str, Any]]:
        """处理 ON_CHATTER_STEP 事件。

        根据聊天流状态决定是否跳过本次 Tick。
        """
        stream_id: str = params.get("stream_id", "")
        if not stream_id:
            return EventDecision.PASS, params

        context = params.get("context")
        if context is None:
            return EventDecision.PASS, params

        chat_type: str = getattr(context, "chat_type", "") or ""

        # 私聊永远放行，不拦截
        if chat_type == "private":
            return EventDecision.PASS, params

        state_entry = self._ensure_state(stream_id)
        current_state: str = state_entry["state"]

        if current_state == _STATE_ACTIVE:
            return self._handle_active_tick(stream_id, state_entry, params)

        # inertial 状态
        return self._handle_inertial_tick(stream_id, state_entry, params)

    def _handle_active_tick(
        self,
        stream_id: str,
        state_entry: dict[str, Any],
        params: dict[str, Any],
    ) -> tuple[EventDecision, dict[str, Any]]:
        """处理积极态下的 Tick。

        放行所有 Tick，但检查是否需要回退到惰性态。
        """
        last_reply_time = state_entry.get("last_reply_time")
        cooldown = self._get_cooldown_delay()
        now = time.time()

        if last_reply_time is not None and (now - last_reply_time) > cooldown:
            self._reset_to_inertial(stream_id)
            # 回退到惰性态后，当成惰性 Tick 处理
            new_entry = self._ensure_state(stream_id)
            return self._handle_inertial_tick(stream_id, new_entry, params)

        # 仍在积极态，放行
        return EventDecision.SUCCESS, params

    def _handle_inertial_tick(
        self,
        stream_id: str,
        state_entry: dict[str, Any],
        params: dict[str, Any],
    ) -> tuple[EventDecision, dict[str, Any]]:
        """处理惰性态下的 Tick。

        仅在计数器达到 delay_multiplier 的倍数时放行，其余跳过。
        """
        multiplier = self._get_multiplier()
        state_entry["skip_count"] = state_entry.get("skip_count", 0) + 1
        skip_count: int = state_entry["skip_count"]

        if skip_count % multiplier == 0:
            logger.debug(
                f"stream={stream_id[:8]}, inertial skip_count={skip_count}, 放行"
            )
            return EventDecision.SUCCESS, params

        # 跳过本次 Tick
        params["continue"] = False
        logger.debug(
            f"stream={stream_id[:8]}, inertial skip_count={skip_count}/{multiplier}, 跳过"
        )
        return EventDecision.SUCCESS, params

    # ------------------------------------------------------------------
    # ON_MESSAGE_SENT
    # ------------------------------------------------------------------

    def _handle_message_sent(
        self, params: dict[str, Any]
    ) -> tuple[EventDecision, dict[str, Any]]:
        """处理 ON_MESSAGE_SENT 事件。

        Bot 发言后将对应聊天流切换为积极态。
        """
        message = params.get("message")
        if message is None:
            return EventDecision.PASS, params

        stream_id: str = getattr(message, "stream_id", "") or ""
        if not stream_id:
            return EventDecision.PASS, params

        chat_type: str = getattr(message, "chat_type", "") or ""

        # 私聊不追踪状态
        if chat_type == "private":
            return EventDecision.PASS, params

        self._reset_to_active(stream_id)
        return EventDecision.PASS, params
