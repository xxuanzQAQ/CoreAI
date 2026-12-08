"""插件共用常量。

单独成模块是为了让「AI 关闭时不加载唤醒链路」的取舍不影响命令侧：
命令与钩子都要读同一份前缀定义。
"""

PLUGIN_ID = "CoreAIWake"

# Plugins(force_prefix=[...]) 的三份写法；唤醒词不允许等于其中任何一项
CORE_PREFIXES = ("core", "Core", "CORE")
