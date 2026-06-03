"""惰性聊天插件入口。

加载后注册事件处理器，在群聊中根据 Bot 参与状态动态调整检查频率。
"""

from __future__ import annotations

from src.app.plugin_system.base import BasePlugin, register_plugin

from .config import InertialChatConfig
from .event_handler import InertialChatHandler


@register_plugin
class InertialChatPlugin(BasePlugin):
    """惰性聊天插件。

    效果：
    - 群聊中 Bot 未参与话题时，降低检查频率（长延迟 = 默认延迟 × 倍率）
    - 一旦 Bot 回复，此后每次检查间隔恢复为短延迟（默认延迟）
    - 若在长延迟时间内 Bot 未再回复，自动回退为惰性模式
    - 私聊始终以短延迟运行，不受影响
    """

    plugin_name: str = "inertial_chat"
    plugin_description: str = "惰性聊天模式：群聊中未参与时降低检查频率，参与后恢复正常"
    plugin_version: str = "1.0.0"

    configs: list[type] = [InertialChatConfig]
    dependent_components: list[str] = []

    def get_components(self) -> list[type]:
        """返回插件组件类列表。"""
        config = self.config
        if config is not None and not getattr(config.plugin, "enabled", True):
            return []
        return [InertialChatHandler]
