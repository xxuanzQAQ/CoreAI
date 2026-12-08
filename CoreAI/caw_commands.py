"""``core唤醒词`` 与 ``coreat开启 / coreat关闭`` 命令。

权限用两个 SV 表达，框架的 pm / area 鉴权直接生效：私聊任何用户可改（pm=6），
群里只有群主与管理员可改（pm=3）。
"""

from __future__ import annotations

from typing import Optional

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event

from .caw_const import CORE_PREFIXES
from .caw_persona import describe_names, persona_surfaces
from .caw_database import get_setting, update_setting

sv_wake_private = SV("AI唤醒词设置-私聊", pm=6, area="DIRECT", priority=4, aside=False)
sv_wake_group = SV("AI唤醒词设置-群聊", pm=3, area="GROUP", priority=4, aside=False)

RESET_WORDS = frozenset({"重置", "默认", "恢复默认", "清除", "reset", "default"})
MIN_WAKE_LEN = 2
MAX_WAKE_LEN = 16
USAGE = "用法：core唤醒词 <唤醒词>｜core唤醒词 重置｜coreat开启｜coreat关闭"


def _scope_of(ev: Event) -> tuple[str, str, str]:
    """(session_id, 会话类型, 群号或用户号)。"""
    if ev.user_type == "direct":
        return ev.session_id, "private", str(ev.user_id or "")
    return ev.session_id, "group", str(ev.group_id or "")


def _scope_label(session_type: str) -> str:
    return "私聊" if session_type == "private" else "群聊"


def _validate(word: str) -> Optional[str]:
    """唤醒词不合法时返回提示，合法返回 None。"""
    if any(char.isspace() for char in word):
        return "唤醒词不能包含空格。"
    if len(word) < MIN_WAKE_LEN:
        return f"唤醒词至少 {MIN_WAKE_LEN} 个字。"
    if len(word) > MAX_WAKE_LEN:
        return f"唤醒词最多 {MAX_WAKE_LEN} 个字。"
    if word.lower() in {prefix.lower() for prefix in CORE_PREFIXES}:
        return "唤醒词不能是 core，core 是命令前缀。"
    return None


async def _describe(ev: Event) -> str:
    """当前会话的唤醒配置与用法。"""
    session_id, session_type, target_id = _scope_of(ev)
    snapshot = await get_setting(session_id, session_type, target_id)
    surfaces = persona_surfaces(session_id)
    default_names = describe_names(surfaces.wake_names if surfaces else ())
    lines = [f"📌 [AI唤醒词] 当前会话：{_scope_label(session_type)}"]
    if snapshot.customized:
        lines.append(f"自定义唤醒词：{snapshot.wake_word}")
        lines.append(f"默认唤醒词：{default_names}（已停用，不再单独唤醒）")
    else:
        lines.append("自定义唤醒词：未设置，按默认唤醒词响应")
        lines.append(f"默认唤醒词：{default_names}")
    lines.append(f"@或引用触发：{'开启' if snapshot.at_enabled else '关闭'}")
    lines.append(USAGE)
    if surfaces is None:
        lines.append("注意：当前会话没有匹配到人格配置，AI 不会回应；请先在控制台检查人格启用范围。")
    elif session_type == "private":
        lines.append("私聊里 AI 对每条消息都回应，唤醒词只影响群聊。")
    return "\n".join(lines)


async def _handle_wake_word(bot: Bot, ev: Event) -> None:
    """设置 / 查询 / 重置当前会话的唤醒词。"""
    text = ev.text.strip()
    if not text:
        await bot.send(await _describe(ev))
        return
    session_id, session_type, target_id = _scope_of(ev)
    if text in RESET_WORDS:
        await update_setting(session_id, session_type, target_id, wake_word="")
        await bot.send("✅ [AI唤醒词] 已恢复默认唤醒词，本会话按人格默认唤醒词响应。")
        return
    error = _validate(text)
    if error:
        await bot.send(f"❌ [AI唤醒词] {error}")
        return
    snapshot = await update_setting(session_id, session_type, target_id, wake_word=text)
    lines = [f"✅ [AI唤醒词] 本会话唤醒词已设为「{snapshot.wake_word}」。"]
    if session_type == "private":
        lines.append("私聊里 AI 对每条消息都回应，唤醒词只影响群聊。")
    else:
        lines.append(f"之后在群里发「{snapshot.wake_word} 你的问题」即可唤醒 AI。")
        if snapshot.at_enabled:
            lines.append("@ 与引用回复照样能唤醒。")
        else:
            lines.append("当前已关闭 @ 与引用触发，只能靠唤醒词触发。")
    lines.append("恢复默认：core唤醒词 重置")
    await bot.send("\n".join(lines))


async def _handle_at_switch(bot: Bot, ev: Event) -> None:
    """开启 / 关闭 @ 与引用回复触发 AI。"""
    enabled = ev.command == "at开启"
    session_id, session_type, target_id = _scope_of(ev)
    await update_setting(session_id, session_type, target_id, at_enabled=enabled)
    if session_type == "private":
        await bot.send("✅ [AI唤醒词] 已保存。私聊没有 @ 与引用触发，AI 照常回应每条消息。")
        return
    if enabled:
        await bot.send("✅ [AI唤醒词] 已开启：@ 机器人与引用回复可以唤醒 AI。")
        return
    await bot.send("✅ [AI唤醒词] 已关闭：@ 机器人与引用回复不再唤醒 AI。唤醒词仍然有效。")


sv_wake_private.on_command(("唤醒词",), block=True)(_handle_wake_word)
sv_wake_group.on_command(("唤醒词",), block=True)(_handle_wake_word)
sv_wake_private.on_fullmatch(("at开启", "at关闭"), block=True)(_handle_at_switch)
sv_wake_group.on_fullmatch(("at开启", "at关闭"), block=True)(_handle_at_switch)
