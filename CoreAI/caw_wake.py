"""用会话自定义唤醒词唤醒 AI。

框架只认「人格名 + 人格唤醒关键词 + 框架别名」；本模块在消息层补一条自定义唤醒词通道：
命中后按 ``name`` 唤醒项投进收件箱调度器，后面的记忆、工具、出站与 @ 触发完全一致。
框架默认唤醒已经成立时直接让给框架，避免同一条消息回两次。
"""

from __future__ import annotations

import time
from typing import Optional

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.logger import logger
from gsuid_core.models import Event
from gsuid_core.ai_core.startup import is_ai_core_ready
from gsuid_core.message_history import get_history_manager
from gsuid_core.ai_core.inbox.state import WakeItem, WakeKind, PendingEntry, classify_wake
from gsuid_core.message_history.link import EventLink
from gsuid_core.ai_core.followup_window import in_followup_window
from gsuid_core.ai_core.inbox.scheduler import get_inbox_scheduler
from gsuid_core.ai_core.configs.ai_config import ai_config

from .caw_persona import persona_surfaces
from .caw_database import get_setting

sv_wake = SV("AI唤醒词触发", pm=6, area="ALL", priority=4)

# 这三类触发器是「用户想执行一条命令」，命令自己会答，AI 不再接话
_COMMAND_TYPES = frozenset({"command", "fullmatch", "prefix"})


def find_link(ev: Event) -> Optional[EventLink]:
    """从 A 轨反查这条消息的结构链接（@ 边与引用边）。"""
    msg_id = str(ev.msg_id or "")
    if not msg_id:
        return None
    record = get_history_manager().find_by_msg_id(ev, msg_id)
    if record is None:
        return None
    return record.link


def _followup_active(ev: Event) -> bool:
    """该用户此刻是否处于免唤醒续聊窗口内；框架会自己接这类消息。"""
    window = int(ai_config.get_config("follow_up_window").data)
    if window <= 0 or not ev.group_id or ev.at_list:
        return False
    max_total = int(ai_config.get_config("follow_up_max_total").data)
    max_replies = (
        int(ai_config.get_config("follow_up_max_replies").data) if "follow_up_max_replies" in ai_config.config else 2
    )
    return in_followup_window(ev.session_id, str(ev.user_id or ""), window, max_total, max_replies)


def framework_wake_kind(ev: Event, *, with_followup: bool) -> Optional[WakeKind]:
    """复刻 ``handler`` 的结构唤醒判定。

    返回非 None 表示框架会自己接这条消息。``with_followup=False`` 时不算续聊窗，
    给钩子用：钩子只关心「@ / 引用 / 呼名」三类被明确定义的唤醒。
    """
    link = find_link(ev)
    if link is None:
        return None
    surfaces = persona_surfaces(ev.session_id)
    if surfaces is None:
        return None
    return classify_wake(
        user_type=ev.user_type or "group",
        at_self=link.at_self,
        reply_to_author=link.reply_to_author,
        raw_text=ev.raw_text or "",
        wake_names=surfaces.wake_names,
        in_followup=_followup_active(ev) if with_followup else False,
        has_at_others=any(str(uid) != str(ev.bot_self_id) for uid in link.at_targets),
    )


def _scope_allowed(ev: Event) -> bool:
    """AI 黑白名单与范围内的禁言必须照样生效。"""
    black_list = [str(item) for item in ai_config.get_config("black_list").data if item]
    white_list = [str(item) for item in ai_config.get_config("white_list").data if item]
    user_id = str(ev.user_id or "")
    group_id = str(ev.group_id) if ev.group_id else ""
    if black_list and (user_id in black_list or (group_id and group_id in black_list)):
        return False
    if white_list and not (user_id in white_list or (group_id and group_id in white_list)):
        return False
    from gsuid_core.buildin_plugins.core_command.core_ai_control.state import is_scope_banned

    return not is_scope_banned(ev.session_id)


def _is_command_message(ev: Event) -> bool:
    """这条消息会命中某个命令触发器：命令自己会答，别让 AI 再回一句。

    只认 command / fullmatch / prefix 三类明确命令形态；keyword、regex 等会命中
    闲聊文本的触发器不算，否则一句平常话就可能把 AI 静默掉。
    """
    from gsuid_core.trigger_index import get_trigger_index

    index = get_trigger_index()
    for trigger in index.candidates(ev):
        if trigger.type not in _COMMAND_TYPES:
            continue
        if trigger.check_command(ev):
            return True
    return False


@sv_wake.on_message()
async def wake_on_custom_word(bot: Bot, ev: Event) -> None:
    """消息里出现本会话的自定义唤醒词时，按呼名唤醒项投递一轮 AI。"""
    if ev.user_type == "direct" or not ev.raw_text:
        return
    # 协议端会把 Bot 自己发的消息也上报；唤醒词命中的是它自己的话时不再自激。
    if str(ev.user_id or "") == str(ev.bot_self_id or ""):
        return
    snapshot = await get_setting(ev.session_id, "group", str(ev.group_id or ""))
    if not snapshot.customized or snapshot.wake_word not in ev.raw_text:
        return
    if _is_command_message(ev):
        return
    if not is_ai_core_ready() or not _scope_allowed(ev):
        return
    if framework_wake_kind(ev, with_followup=True) is not None:
        return
    surfaces = persona_surfaces(ev.session_id)
    if surfaces is None:
        return
    link = find_link(ev)
    seq = link.seq if link is not None else get_history_manager().head_seq(ev) + 1
    item = WakeItem(
        seq=seq,
        user_id=str(ev.user_id or ""),
        kind="name",
        strength="hard",
        created_at=time.time(),
        explicit_call=True,
    )
    get_inbox_scheduler().submit(
        bot.bot,
        PendingEntry(item=item, event=ev, persona_name=surfaces.persona_name),
    )
    logger.info(f"[CoreAIWake] 自定义唤醒词命中，会话 {ev.session_id} 唤醒词 {snapshot.wake_word}")
