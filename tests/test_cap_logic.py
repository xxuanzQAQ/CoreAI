"""CoreAI 人格纯逻辑单测：名字校验、SV 权限与命令接线。

不连数据库、不连 LLM、不启动 core：只用合成事件和已登记触发器。
"""

from typing import Literal

import pytest

from CoreAI import cap_commands  # noqa: F401
from gsuid_core.sv import SL
from CoreAI.cap_const import PersonaImportError, validate_persona_name
from gsuid_core.models import Event
from gsuid_core.trigger import Trigger
from CoreAI.cap_commands import _session_target

GROUP_SV = "AI自定义人格-群聊"
PRIVATE_SV = "AI自定义人格-私聊"

UserType = Literal["group", "direct"]


def _event(text: str, user_type: UserType = "group") -> Event:
    ev = Event(
        bot_id="onebot",
        bot_self_id="bot_self",
        msg_id="msg_1",
        user_type=user_type,
        group_id="group_1" if user_type == "group" else None,
        user_id="100000001",
        user_pm=3,
    )
    ev.WS_BOT_ID = "onebot"
    ev.raw_text = text
    return ev


def _matched(sv_name: str, text: str, user_type: UserType = "group") -> list[Trigger]:
    sv = SL.lst[sv_name]
    found: list[Trigger] = []
    for bucket in sv.TL.values():
        for trigger in bucket.values():
            if trigger.check_command(_event(text, user_type)):
                found.append(trigger)
    return found


def test_validate_name_accepts_plain_word() -> None:
    assert validate_persona_name("测试用户A") == "测试用户A"
    assert validate_persona_name("  测试角色  ") == "测试角色"


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ("", "不能为空"),
        ("一二三四五六七八九十一二三四五六七八九十一", "最多"),
        ("测试 角色", "空格"),
        ("测试/角色", "符号"),
        ("core", "core"),
        ("CORE", "core"),
        ("默认", "留给"),
    ],
)
def test_validate_name_rejects_bad_word(raw: str, fragment: str) -> None:
    with pytest.raises(PersonaImportError) as excinfo:
        validate_persona_name(raw)
    assert fragment in excinfo.value.message


def test_session_target_splits_group_and_direct() -> None:
    group_ev = _event("core人格列表")
    assert _session_target(group_ev) == ("group_1", False)

    direct_ev = _event("core人格列表", "direct")
    assert _session_target(direct_ev) == ("100000001", True)


def test_sv_permissions_use_group_admin_and_open_direct() -> None:
    group = SL.lst[GROUP_SV]
    private = SL.lst[PRIVATE_SV]
    assert (group.pm, group.area) == (3, "GROUP")
    assert (private.pm, private.area) == (6, "DIRECT")


def test_commands_reach_both_sessions() -> None:
    assert _matched(GROUP_SV, "core导入人格 测试角色 这是一段测试人格设定正文")
    assert _matched(GROUP_SV, "core人格列表")
    assert _matched(GROUP_SV, "core切换人格 测试角色")
    assert _matched(GROUP_SV, "core切换人格 默认")

    assert _matched(PRIVATE_SV, "core导入人格 测试角色", "direct")
    assert _matched(PRIVATE_SV, "core人格列表", "direct")
