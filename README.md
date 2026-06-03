# inertial_chat - 惰性聊天插件

在群聊中根据 Bot 的参与状态动态调整检查频率，降低未参与时的资源消耗。

## 功能

- **惰性模式**：Bot 未参与群聊话题时，每隔 N 个系统 Tick 才检查一次是否需要回复（默认 N=6，即默认延迟的 6 倍），减少不必要的 LLM 调用
- **积极模式**：Bot 回复后自动切换为积极模式，每个 Tick 都正常检查，保持及时响应
- **自动回退**：在积极模式下，若 Bot 超过冷却时间（默认 = 系统 Tick 间隔 × 6）未再次发言，自动回退为惰性模式
- **私聊不受影响**：私聊始终以正常频率运行，不进行任何拦截

## 工作原理

维护一个以 `stream_id` 为键的状态表，记录每个聊天流的当前状态：

| 状态 | 含义 | 行为 |
|------|------|------|
| `inertial`（惰性） | Bot 未参与话题 | 连续跳过 N-1 个 Tick，第 N 个 Tick 放行 |
| `active`（积极） | Bot 已参与回复 | 所有 Tick 放行，但持续检查冷却时间 |

### 状态转换

```
进入群聊 ──→ [inertial] ──(累计 N 个 Tick)──→ 放行本次 Tick
                ↑                                    │
                │                          (chatter 选择回复)
                │                                    │
                │                                    ↓
                │                               [active]
                │                                    │
                └───(超过冷却时间未发言)───────────────┘
```

### 事件订阅

- `ON_CHATTER_STEP`：在 Chatter 每步执行前触发，惰性态下可设置 `continue=False` 跳过本次执行
- `ON_MESSAGE_SENT`：Bot 发送消息后触发，将对应聊天流标记为积极态

## 配置

配置文件路径：`config/plugins/inertial_chat/config.toml`

```toml
[plugin]
# 是否启用惰性聊天模式
enabled = true
# 长延迟倍率（惰性态下每隔 N 个 Tick 放行一次）
inertial_delay_multiplier = 6
# 积极态冷却倍率（超过 Tick 间隔 × 此值 未发言则回退惰性）
active_cooldown_multiplier = 6
```

默认系统 Tick 间隔为 5 秒，因此默认长延迟约为 30 秒。
