"""人格侧的默认唤醒名：人格名 + 人格唤醒关键词 + 框架别名。

与 ``handler`` 的判定同源：那边算出来直接喂给 ``classify_wake``，本模块把同一组名字
暴露给命令（展示）与钩子（判断默认呼名是否成立）。人格配置在框架里是内存对象，
这里不做缓存，避免改配置后读到旧值。
"""

from __future__ import annotations

from typing import Optional
from dataclasses import dataclass

from gsuid_core.config import core_config


@dataclass(frozen=True, slots=True)
class PersonaSurfaces:
    """当前会话的人格与它的默认唤醒名。"""

    persona_name: str
    wake_names: tuple[str, ...]


def _framework_aliases() -> tuple[str, ...]:
    aliases = core_config.get_config("framework_aliases")
    if not isinstance(aliases, list):
        return ()
    return tuple(str(alias) for alias in aliases if str(alias).strip())


def persona_surfaces(session_id: str) -> Optional[PersonaSurfaces]:
    """当前会话生效的人格与默认唤醒名；没有可用人格返回 None。"""
    from gsuid_core.ai_core.persona.config import persona_config_manager

    persona_name = persona_config_manager.get_persona_for_session(session_id)
    if not persona_name:
        return None
    keywords = persona_config_manager.get_config(persona_name).get_config("keywords").data
    names: list[str] = [persona_name]
    if isinstance(keywords, list):
        names.extend(str(keyword) for keyword in keywords)
    names.extend(_framework_aliases())
    deduped = tuple(dict.fromkeys(name for name in names if name))
    return PersonaSurfaces(persona_name=persona_name, wake_names=deduped)


def describe_names(names: tuple[str, ...]) -> str:
    """把唤醒名拼成一行给人看的文本。"""
    return " / ".join(names) if names else "（未配置人格）"
