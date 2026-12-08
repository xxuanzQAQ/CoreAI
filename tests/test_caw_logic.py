"""CoreAI 唤醒词纯逻辑单测：唤醒词校验、命令接线与 H01 决策矩阵。

不连数据库、不连 LLM、不启动 core：只用合成事件和桩函数。
"""

import asyncio
import inspect
from typing import Literal, Optional

import pytest

from CoreAI import caw_policy
from gsuid_core.sv import SL
from CoreAI.caw_wake import _is_command_message, framework_wake_kind
from gsuid_core.models import Event
from CoreAI.caw_persona import describe_names
from gsuid_core.trigger import Trigger
from CoreAI.caw_commands import _scope_of, _validate
from CoreAI.caw_database import SessionWake
from gsuid_core.ai_core.hooks import HookDecision, AgentHookPoint, AgentHookResult, AgentHookContext
from gsuid_core.ai_core.inbox.state import WakeKind

GROUP_SV = "AI唤醒词设置-群聊"
PRIVATE_SV = "AI唤醒词设置-私聊"

UserType = Literal["group", "direct"]


def _event(text: str, user_type: UserType = "group") -> Event:
    ev = Event(
        bot_id="onebot",
        bot_self_id="bot_self",
        msg_id="msg_1",
        user_type=user_type,
        group_id="group_1" if user_type != "direct" else None,
        user_id="100000001",
        user_pm=3,
    )
    ev.WS_BOT_ID = "onebot"
    ev.real_bot_id = "onebot"
    ev.raw_text = text
    return ev


def _context(ev: Event) -> AgentHookContext:
    return AgentHookContext(
        point=AgentHookPoint.BEFORE_AI_CHAT,
        ev=ev,
        session_id=ev.session_id,
        create_by="Chat",
    )


def _decision(
    monkeypatch: pytest.MonkeyPatch,
    *,
    snapshot: Optional[SessionWake],
    kind: Optional[WakeKind],
    text: str,
    user_type: UserType = "group",
) -> Optional[HookDecision]:
    monkeypatch.setattr(caw_policy, "cached_setting", lambda session_id: snapshot)
    monkeypatch.setattr(caw_policy, "framework_wake_kind", lambda ev, *, with_followup: kind)

    async def _call() -> Optional[AgentHookResult | HookDecision]:
        raw = caw_policy.enforce_wake_policy(_context(_event(text, user_type)))
        if not inspect.isawaitable(raw):
            raise AssertionError("BEFORE_AI_CHAT 钩子必须是协程")
        return await raw

    result = asyncio.run(_call())
    if result is None:
        return None
    if isinstance(result, AgentHookResult):
        return result.decision
    return result


def _matched(group: str, text: str) -> list[Trigger]:
    sv = SL.lst[group]
    found: list[Trigger] = []
    for bucket in sv.TL.values():
        for trigger in bucket.values():
            if trigger.check_command(_event(text)):
                found.append(trigger)
    return found


def test_validate_accepts_plain_word() -> None:
    assert _validate("小岸") is None
    assert _validate("Corey") is None


@pytest.mark.parametrize(
    ("word", "fragment"),
    [
        ("小 岸", "空格"),
        ("", "至少"),
        ("岸", "至少"),
        ("一二三四五六七八九十一二三四五六七", "最多"),
        ("core", "core"),
        ("CORE", "core"),
    ],
)
def test_validate_rejects_bad_word(word: str, fragment: str) -> None:
    message = _validate(word)
    assert message is not None
    assert fragment in message


def test_scope_of_group_and_private() -> None:
    group = _event("随便说说")
    assert _scope_of(group) == (group.session_id, "group", "group_1")
    private = _event("随便说说", user_type="direct")
    assert _scope_of(private) == (private.session_id, "private", "100000001")


def test_command_message_is_not_a_greeting() -> None:
    assert _is_command_message(_event("core唤醒词 小岸"))
    assert _is_command_message(_event("coreat关闭"))
    assert not _is_command_message(_event("小岸 今天天气怎么样"))


def test_describe_names() -> None:
    assert describe_names(("小岸", "GsCore")) == "小岸 / GsCore"
    assert describe_names(()) == "（未配置人格）"


def test_commands_registered_with_required_permissions() -> None:
    group = SL.lst[GROUP_SV]
    private = SL.lst[PRIVATE_SV]
    assert (group.pm, group.area) == (3, "GROUP")
    assert (private.pm, private.area) == (6, "DIRECT")

    set_words = _matched(GROUP_SV, "core唤醒词 小岸")
    assert len(set_words) == 1, "core唤醒词 未注册到群聊 SV"
    assert asyncio.run(set_words[0].get_command(_event("core唤醒词 小岸"))).text == "小岸"

    closed = _matched(GROUP_SV, "coreat关闭")
    assert len(closed) == 1, "coreat关闭 未注册到群聊 SV"
    assert asyncio.run(closed[0].get_command(_event("coreat关闭"))).command == "at关闭"

    opened = _matched(GROUP_SV, "coreat开启")
    assert len(opened) == 1, "coreat开启 未注册到群聊 SV"
    assert asyncio.run(opened[0].get_command(_event("coreat开启"))).command == "at开启"

    assert len(_matched(PRIVATE_SV, "core唤醒词 小岸")) == 1
    assert len(_matched(PRIVATE_SV, "coreat关闭")) == 1


def test_hook_ignores_unconfigured_session(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _decision(monkeypatch, snapshot=None, kind="mention", text="@bot 在吗") is None


def test_hook_allows_default_behavior(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = SessionWake(session_id="s", wake_word="", at_enabled=True)
    assert _decision(monkeypatch, snapshot=snapshot, kind="mention", text="@bot 在吗") is None
    assert _decision(monkeypatch, snapshot=snapshot, kind="name", text="秧秧 在吗") is None


def test_hook_ignores_private_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = SessionWake(session_id="s", wake_word="", at_enabled=False)
    assert _decision(monkeypatch, snapshot=snapshot, kind="mention", text="@bot 在吗", user_type="direct") is None


@pytest.mark.parametrize("kind", ["mention", "quote_self"])
def test_hook_silences_at_and_quote_when_disabled(monkeypatch: pytest.MonkeyPatch, kind: WakeKind) -> None:
    snapshot = SessionWake(session_id="s", wake_word="", at_enabled=False)
    assert _decision(monkeypatch, snapshot=snapshot, kind=kind, text="在吗") is HookDecision.ABORT_RUN


def test_hook_keeps_name_wake_when_only_at_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = SessionWake(session_id="s", wake_word="", at_enabled=False)
    assert _decision(monkeypatch, snapshot=snapshot, kind="name", text="秧秧 在吗") is None


def test_hook_allows_explicit_wake_word_when_at_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = SessionWake(session_id="s", wake_word="小岸", at_enabled=False)
    assert _decision(monkeypatch, snapshot=snapshot, kind="mention", text="@bot 小岸 在吗") is None


def test_hook_silences_default_name_once_wake_word_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = SessionWake(session_id="s", wake_word="小岸", at_enabled=True)
    assert _decision(monkeypatch, snapshot=snapshot, kind="name", text="秧秧 在吗") is HookDecision.ABORT_RUN
    assert _decision(monkeypatch, snapshot=snapshot, kind="name", text="小岸在吗") is None


def test_hook_keeps_quote_and_followup_when_wake_word_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = SessionWake(session_id="s", wake_word="小岸", at_enabled=True)
    assert _decision(monkeypatch, snapshot=snapshot, kind="quote_self", text="接着说") is None
    assert _decision(monkeypatch, snapshot=snapshot, kind=None, text="接着说") is None


def test_framework_kind_returns_none_without_history() -> None:
    """没有 A 轨链接（消息未入库）时框架不会接这条消息，插件通道才补位。"""
    assert framework_wake_kind(_event("小岸 在吗"), with_followup=False) is None
