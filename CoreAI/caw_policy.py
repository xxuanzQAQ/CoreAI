"""H01 钩子：会话级收放 @/引用触发，并让自定义唤醒词取代默认呼名。

``run_passive_interactive_chat`` 在进会话之前 fire 这个点位；返回非 CONTINUE 即本轮静默：
不进模型、不发消息、不写历史。快照只在内存里读，钩子不查库（冷缓存按默认行为放行）。
"""

from __future__ import annotations

from gsuid_core.ai_core.hooks import (
    AgentHookPoint,
    AgentHookResult,
    AgentHookContext,
    on_agent_hook,
    drop_hooks_for_kit,
)

from .caw_wake import framework_wake_kind
from .caw_const import PLUGIN_ID
from .caw_database import cached_setting

# 热重载时框架按模块前缀摘不到插件包路径，先按 kit_id 摘掉自己的旧钩子。
drop_hooks_for_kit(PLUGIN_ID)


@on_agent_hook(AgentHookPoint.BEFORE_AI_CHAT, priority=420, kit_id=PLUGIN_ID)
async def enforce_wake_policy(ctx: AgentHookContext) -> AgentHookResult | None:
    """按会话配置决定这一轮要不要静默。"""
    ev = ctx.ev
    if ctx.create_by != "Chat" or ev is None or ev.user_type == "direct":
        return None
    snapshot = cached_setting(ev.session_id)
    if snapshot is None:
        return None
    if snapshot.at_enabled and not snapshot.customized:
        return None
    text = ev.raw_text or ""
    custom_hit = bool(snapshot.wake_word) and snapshot.wake_word in text
    kind = framework_wake_kind(ev, with_followup=False)
    if not snapshot.at_enabled and not custom_hit and kind in ("mention", "quote_self"):
        return ctx.abort("本会话已关闭@与引用触发")
    if snapshot.customized and not custom_hit and kind == "name":
        return ctx.abort("本会话已改用自定义唤醒词")
    return None
