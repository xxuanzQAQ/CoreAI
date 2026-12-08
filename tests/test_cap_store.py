"""CoreAI 人格落盘与归属逻辑单测。

用临时目录替换 persona 根路径，不连数据库、不连 LLM。
"""

import asyncio
from pathlib import Path

import pytest

from CoreAI import cap_store

BOT_A = "bot_a"
BOT_B = "bot_b"
GROUP = "group_1"
BODY = "这是一段测试人格设定正文，用来验证导入、列表与切换。"


def _setup_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from gsuid_core.ai_core import resource as ai_res_mod
    from gsuid_core.ai_core.meme import pack_model
    from gsuid_core.ai_core.persona import config as persona_cfg_mod, persona as persona_mod

    async def _no_pack(_persona_name: str) -> None:
        return None

    monkeypatch.setattr(persona_mod, "PERSONA_PATH", tmp_path)
    monkeypatch.setattr(ai_res_mod, "PERSONA_PATH", tmp_path)
    monkeypatch.setattr(persona_cfg_mod, "PERSONA_PATH", tmp_path)
    monkeypatch.setattr(persona_cfg_mod.persona_config_manager, "_base_path", tmp_path)
    monkeypatch.setattr(pack_model, "mount_default_pack", _no_pack)
    persona_cfg_mod.persona_config_manager.clear_cache()


def test_import_list_switch_and_reset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_env(tmp_path, monkeypatch)

    async def scenario() -> None:
        name = await cap_store.import_persona(BOT_A, "测试角色", BODY)
        assert name == "测试角色"
        saved = (tmp_path / "测试角色" / "persona.md").read_text(encoding="utf-8")
        assert saved.strip() == BODY

        cards = await cap_store.list_personas(BOT_A)
        assert [card["name"] for card in cards] == ["测试角色"]
        assert cards[0]["char_count"] == len(BODY)
        assert await cap_store.list_personas(BOT_B) == []

        with pytest.raises(cap_store.PersonaImportError) as excinfo:
            await cap_store.import_persona(BOT_B, "测试角色", "另一个账号想抢同一个名字的设定正文。")
        assert "其他 BOT 账号" in excinfo.value.message

        assert cap_store.find_owned_name(BOT_A, "测试角色") == "测试角色"
        assert cap_store.find_owned_name(BOT_B, "测试角色") is None

        await cap_store.bind_to_session(BOT_A, name, GROUP, is_private=False)
        assert cap_store.current_persona("ws1:bot_a:10001:group:group_1") == "测试角色"
        assert cap_store.current_persona("ws1:bot_b:10002:group:group_1") is None

        assert cap_store.unbind_target(BOT_A, GROUP) == ["测试角色"]
        assert cap_store.current_persona("ws1:bot_a:10001:group:group_1") is None

    asyncio.run(scenario())


def test_import_rejects_public_name_and_bad_body(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_env(tmp_path, monkeypatch)

    async def scenario() -> None:
        public_dir = tmp_path / "公开角色"
        public_dir.mkdir(parents=True)
        (public_dir / "persona.md").write_text("控制台里已有的人格", encoding="utf-8")

        with pytest.raises(cap_store.PersonaImportError) as excinfo:
            await cap_store.import_persona(BOT_A, "公开角色", BODY)
        assert "已经有人格" in excinfo.value.message

        with pytest.raises(cap_store.PersonaImportError) as short_exc:
            await cap_store.import_persona(BOT_A, "太短了", "太短")
        assert "至少要" in short_exc.value.message

    asyncio.run(scenario())


def test_bind_rejects_foreign_persona(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _setup_env(tmp_path, monkeypatch)

    async def scenario() -> None:
        await cap_store.import_persona(BOT_A, "测试角色", BODY)
        with pytest.raises(cap_store.PersonaImportError) as excinfo:
            await cap_store.bind_to_session(BOT_B, "测试角色", GROUP, is_private=False)
        assert "不是本 BOT 账号" in excinfo.value.message

    asyncio.run(scenario())
