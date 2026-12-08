# ruff: noqa: E402, F401, I001
"""CoreAI 插件入口：AI 唤醒词 + AI 自定义人格。

``Plugins(...)`` 必须先执行，之后的有序导入负责注册库表、命令与 AI 集成。
AI 关闭时只留命令与库表，唤醒链路与钩子不加载（不拉 pydantic_ai 重栈）。
"""

from gsuid_core.sv import Plugins
from gsuid_core.ai_core.configs.ai_config import ai_config

Plugins(
    name="CoreAI",
    force_prefix=["core", "Core", "CORE"],
    allow_empty_prefix=False,
    alias=["唤醒词设置", "AI唤醒词", "AI自定义人格", "人格导入"],
)

from . import caw_database  # noqa: E402,F401
from . import caw_commands  # noqa: E402,F401
from . import cap_commands  # noqa: E402,F401
from .version import CoreAI_version  # noqa: E402

if ai_config.get_config("enable").data:
    from . import caw_wake  # noqa: E402,F401
    from . import caw_policy  # noqa: E402,F401
    from . import caw_knowledge  # noqa: E402,F401
    from .caw_knowledge import register_knowledge  # noqa: E402

    register_knowledge()

__all__ = ["CoreAI_version"]
