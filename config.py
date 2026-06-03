"""惰性聊天插件配置。

配置文件默认路径：config/plugins/inertial_chat/config.toml
"""

from __future__ import annotations

from src.app.plugin_system.base import BaseConfig, Field, SectionBase, config_section


class InertialChatConfig(BaseConfig):
    """惰性聊天插件配置。"""

    config_name = "config"
    config_description = "惰性聊天插件配置"

    @config_section("plugin")
    class PluginSection(SectionBase):
        """插件主配置。"""

        enabled: bool = Field(default=True, description="是否启用惰性聊天模式")
        inertial_delay_multiplier: int = Field(
            default=6,
            ge=2,
            le=120,
            description="长延迟倍率。惰性状态下每次检查的间隔 = 系统 Tick 间隔 × 此倍率",
        )
        active_cooldown_multiplier: int = Field(
            default=6,
            ge=2,
            le=120,
            description="积极状态下回退到惰性的冷却倍率。距上次发言超过 系统 Tick 间隔 × 此倍率 则回退",
        )

    plugin: PluginSection = Field(default_factory=PluginSection)
