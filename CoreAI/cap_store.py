"""人格卡落盘、BOT 账号归属与切换。

人格正文落成真实 persona 目录（复用框架的人设装配与热重载），归属写在
``config.json`` 的 ``bot_ids``：为空表示公开人格，非空则框架只让列出的账号选用。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional, TypedDict

from gsuid_core.logger import logger

from .cap_const import MAX_CONTENT_LEN, MIN_CONTENT_LEN, PersonaImportError, validate_persona_name

if TYPE_CHECKING:
    from gsuid_core.ai_core.persona.config import StringConfig


class PersonaCard(TypedDict):
    """列表展示用的人格摘要。"""

    name: str
    char_count: int
    bound_targets: List[str]


def _config(name: str) -> StringConfig:
    from gsuid_core.ai_core.persona.config import persona_config_manager

    return persona_config_manager.get_config(name)


def _config_list(config: StringConfig, key: str) -> List[str]:
    from gsuid_core.utils.plugins_config.models import GsListStrConfig

    item = config.get_config(key)
    assert isinstance(item, GsListStrConfig), f"persona 配置项 {key} 不是字符串列表"
    return list(item.data)


def _owned_names(bot_id: str) -> List[str]:
    """该 BOT 账号导入过的人格里，磁盘上人格卡仍然存在的那些。"""
    from gsuid_core.ai_core.persona import Persona
    from gsuid_core.ai_core.persona.config import persona_config_manager

    names: List[str] = []
    for name, config in persona_config_manager.get_all_configs().items():
        if bot_id not in _config_list(config, "bot_ids"):
            continue
        if Persona(name).exists():
            names.append(name)
    return sorted(names)


async def list_personas(bot_id: str) -> List[PersonaCard]:
    """本 BOT 账号可查看 / 可切换的人格清单。"""
    from gsuid_core.ai_core.persona import Persona

    cards: List[PersonaCard] = []
    for name in _owned_names(bot_id):
        content = await Persona(name).load_content()
        cards.append(
            {
                "name": name,
                "char_count": len(content),
                "bound_targets": _config_list(_config(name), "target_groups"),
            }
        )
    return cards


async def import_persona(bot_id: str, raw_name: str, content: str) -> str:
    """写入人格卡并登记归属，返回最终人格名；不合法抛 PersonaImportError。"""
    from gsuid_core.ai_core.persona import Persona, save_persona

    name = validate_persona_name(raw_name)
    body = content.strip()
    if len(body) < MIN_CONTENT_LEN:
        raise PersonaImportError(f"设定正文至少要 {MIN_CONTENT_LEN} 个字。")
    if len(body) > MAX_CONTENT_LEN:
        raise PersonaImportError(f"设定正文最多 {MAX_CONTENT_LEN} 个字，当前 {len(body)} 个字。")

    config = _config(name)
    owners = _config_list(config, "bot_ids")
    if owners and bot_id not in owners:
        raise PersonaImportError(f"「{name}」已经被其他 BOT 账号导入了，换个名字吧。")
    if not owners and Persona(name).exists():
        raise PersonaImportError(f"已经有人格「{name}」了，换个名字吧。")

    await save_persona(name, body)
    if not owners:
        if not config.set_config("scope", "specific"):
            raise PersonaImportError("人格启用范围写入失败，请稍后重试。")
        if not config.set_config("target_groups", []):
            raise PersonaImportError("人格绑定位写入失败，请稍后重试。")
        if not config.set_config("bot_ids", [bot_id]):
            raise PersonaImportError("人格归属写入失败，请稍后重试。")
    logger.info(f"[CoreAIPersona] BOT {bot_id} 导入人格「{name}」，正文 {len(body)} 字")
    return name


def find_owned_name(bot_id: str, raw: str) -> Optional[str]:
    """在本 BOT 账号导入的人格里按名字找（大小写不敏感），找不到返回 None。"""
    wanted = raw.strip()
    if not wanted:
        return None
    owned = _owned_names(bot_id)
    if wanted in owned:
        return wanted
    lowered = wanted.lower()
    for name in owned:
        if name.lower() == lowered:
            return name
    return None


async def bind_to_session(bot_id: str, persona_name: str, target_id: str, *, is_private: bool) -> None:
    """把当前群 / 私聊切到该人格；不属于这个账号或写入失败抛 PersonaImportError。"""
    from gsuid_core.ai_core.persona.config import persona_config_manager

    if not target_id:
        raise PersonaImportError("拿不到当前群号或用户 ID，没法绑定人格。")
    if persona_name not in _owned_names(bot_id):
        raise PersonaImportError(f"「{persona_name}」不是本 BOT 账号导入的人格。")
    ok, message = persona_config_manager.assign_target_to_persona(persona_name, target_id, is_private=is_private)
    if not ok:
        raise PersonaImportError(message or "切换失败，请稍后重试。")
    if is_private:
        from gsuid_core.ai_core.proactive.dm_lease import revoke_dm_lease

        revoke_dm_lease(target_id, bot_id)


def unbind_target(bot_id: str, target_id: str) -> List[str]:
    """把当前群 / 私聊从本 BOT 账号导入的人格上解绑，返回解绑掉的人格名。"""
    from gsuid_core.ai_core.persona.config import persona_config_manager

    cleared: List[str] = []
    for name in _owned_names(bot_id):
        targets = _config_list(_config(name), "target_groups")
        if target_id not in targets:
            continue
        rest = [target for target in targets if target != target_id]
        ok, message = persona_config_manager.set_target_groups(name, rest)
        if not ok:
            raise PersonaImportError(message or "解绑失败，请稍后重试。")
        cleared.append(name)
    return cleared


def current_persona(session_id: str) -> Optional[str]:
    """当前会话实际生效的人格名（可能是公开人格，也可能没有）。"""
    from gsuid_core.ai_core.persona.config import persona_config_manager

    return persona_config_manager.get_persona_for_session(session_id)
