"""``core导入人格`` / ``core人格列表`` / ``core切换人格`` 三个命令。

权限用两个 SV 表达：私聊任何用户都能导入（pm=6），群里只有群主与管理员（pm=3）。
归属跟着触发命令的 BOT 账号走（``ev.bot_id``），别的账号看不到也切不到。
"""

from __future__ import annotations

from typing import List

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event

from .cap_const import RESET_WORDS, MAX_NAME_LEN, MAX_CONTENT_LEN, MIN_CONTENT_LEN

sv_persona_private = SV("AI自定义人格-私聊", pm=6, area="DIRECT", priority=4, aside=False)
sv_persona_group = SV("AI自定义人格-群聊", pm=3, area="GROUP", priority=4, aside=False)

IMPORT_USAGE = (
    "❌ [AI自定义人格] 用法：core导入人格 <名字> <设定正文>\n"
    "也可以先发一条设定消息，再引用它发 core导入人格 <名字>。\n"
    f"名字最多 {MAX_NAME_LEN} 个字，正文 {MIN_CONTENT_LEN}–{MAX_CONTENT_LEN} 字。"
)
IMPORT_HINT = "core导入人格 <名字> <设定正文>"
LIST_HINT = "core人格列表"
SWITCH_HINT = "core切换人格 <名字>｜core切换人格 默认"


def _session_target(ev: Event) -> tuple[str, bool]:
    """返回 (群号或用户号, 是否私聊)。"""
    if ev.user_type == "direct":
        return str(ev.user_id or ""), True
    return str(ev.group_id or ""), False


def _scope_label(is_private: bool) -> str:
    return "私聊" if is_private else "群"


def _reset_target_sessions(session_id: str, target_id: str, *, is_private: bool) -> None:
    """移除该会话与同群 / 同私聊的活跃 AI 会话，下一轮按新人格重建。"""
    from gsuid_core.ai_core.session_registry import get_ai_session_registry

    registry = get_ai_session_registry()
    expected_kind = "private" if is_private else "group"
    to_remove: List[str] = []
    for sid in registry.get_all_ai_sessions():
        if sid == session_id:
            to_remove.append(sid)
            continue
        if sid.startswith("HTTP_AGENT:"):
            continue
        parts = sid.split(":", 4)
        if len(parts) == 5 and parts[3] == expected_kind and parts[4] == target_id:
            to_remove.append(sid)
    for sid in to_remove:
        registry.remove_ai_session(sid)


async def handle_import(bot: Bot, ev: Event) -> None:
    from .cap_store import PersonaImportError, import_persona, bind_to_session

    parts = ev.text.strip().split(maxsplit=1)
    if not parts:
        await bot.send(IMPORT_USAGE)
        return
    display_name = parts[0]
    body = parts[1].strip() if len(parts) > 1 else (ev.reply or "").strip()
    if not body:
        await bot.send(IMPORT_USAGE)
        return

    target_id, is_private = _session_target(ev)
    try:
        name = await import_persona(ev.bot_id, display_name, body)
        await bind_to_session(ev.bot_id, name, target_id, is_private=is_private)
    except PersonaImportError as error:
        await bot.send(f"❌ [AI自定义人格] {error.message}")
        return
    except OSError:
        await bot.send("❌ [AI自定义人格] 人格文件写入失败，请稍后重试。")
        return

    _reset_target_sessions(ev.session_id, target_id, is_private=is_private)
    await bot.send(
        f"✅ [AI自定义人格] 已导入「{name}」并切到当前{_scope_label(is_private)}。\n"
        "下一轮对话就按这段设定扮演；只有本 BOT 账号能看到和切换它。"
    )


async def handle_list(bot: Bot, ev: Event) -> None:
    from .cap_store import list_personas, current_persona

    _, is_private = _session_target(ev)
    cards = await list_personas(ev.bot_id)
    active = current_persona(ev.session_id)
    if not cards:
        await bot.send(f"📋 [AI自定义人格] 本 BOT 账号还没有导入过人格。\n先用 {IMPORT_HINT} 导入一段设定。")
        return

    lines = [f"📋 [AI自定义人格] 本 BOT 账号共导入 {len(cards)} 个人格："]
    for index, card in enumerate(cards, start=1):
        mark = "　←当前" if card["name"] == active else ""
        lines.append(f"{index}. {card['name']}（{card['char_count']} 字）{mark}")
    lines.append(f"当前{_scope_label(is_private)}生效人格：{active or '无'}")
    lines.append(f"切换：{SWITCH_HINT}")
    await bot.send("\n".join(lines))


async def _send_status(bot: Bot, ev: Event, *, is_private: bool) -> None:
    from .cap_store import list_personas, current_persona

    cards = await list_personas(ev.bot_id)
    active = current_persona(ev.session_id)
    names = "、".join(card["name"] for card in cards) if cards else "（还没有导入）"
    await bot.send(
        f"📌 [AI自定义人格] 当前{_scope_label(is_private)}生效人格：{active or '无'}\n"
        f"可切换的人格：{names}\n"
        f"切换：{SWITCH_HINT}"
    )


async def handle_switch(bot: Bot, ev: Event) -> None:
    from .cap_store import PersonaImportError, unbind_target, bind_to_session, find_owned_name

    target_id, is_private = _session_target(ev)
    wanted = ev.text.strip()
    if not wanted:
        await _send_status(bot, ev, is_private=is_private)
        return

    if wanted.lower() in RESET_WORDS:
        try:
            cleared = unbind_target(ev.bot_id, target_id)
        except PersonaImportError as error:
            await bot.send(f"❌ [AI自定义人格] {error.message}")
            return
        if not cleared:
            await bot.send(f"❌ [AI自定义人格] 当前{_scope_label(is_private)}没有用本 BOT 账号导入的人格。")
            return
        _reset_target_sessions(ev.session_id, target_id, is_private=is_private)
        await bot.send(f"✅ [AI自定义人格] 已取消绑定（{'、'.join(cleared)}），回到默认人格，下一轮生效。")
        return

    name = find_owned_name(ev.bot_id, wanted)
    if name is None:
        await bot.send(
            f"❌ [AI自定义人格] 本 BOT 账号没有导入「{wanted}」。\n用 {LIST_HINT} 看看清单，或先 {IMPORT_HINT}。"
        )
        return

    try:
        await bind_to_session(ev.bot_id, name, target_id, is_private=is_private)
    except PersonaImportError as error:
        await bot.send(f"❌ [AI自定义人格] {error.message}")
        return

    _reset_target_sessions(ev.session_id, target_id, is_private=is_private)
    await bot.send(f"✅ [AI自定义人格] 当前{_scope_label(is_private)}已切到「{name}」，下一轮对话生效。")


def _register(sv: SV) -> None:
    """同一套 handler 挂到私聊 / 群聊两个 SV 上，权限交给 SV 表达。"""
    sv.on_command(("导入人格", "人格导入"), block=True)(handle_import)
    sv.on_command(("人格列表", "列表人格", "人格清单"), block=True)(handle_list)
    sv.on_command("切换人格", block=True)(handle_switch)


_register(sv_persona_private)
_register(sv_persona_group)
