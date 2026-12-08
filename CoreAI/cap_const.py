"""CoreAIPersona 常量、名字校验与用户可见错误。"""

MIN_NAME_LEN = 1
MAX_NAME_LEN = 20
MIN_CONTENT_LEN = 10
MAX_CONTENT_LEN = 10000
CORE_PREFIXES = ("core", "Core", "CORE")
ILLEGAL_NAME_CHARS = frozenset('/\\:*?"<>|')
RESET_WORDS = frozenset({"默认", "内置", "恢复默认", "清除", "reset", "default"})


class PersonaImportError(ValueError):
    """导入 / 切换人格时的用户可见错误，``message`` 可直接回给用户。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def validate_persona_name(raw: str) -> str:
    """校验人格名字，返回去掉首尾空白后的名字；不合法抛 PersonaImportError。"""
    name = raw.strip()
    if len(name) < MIN_NAME_LEN:
        raise PersonaImportError("人格名字不能为空。")
    if len(name) > MAX_NAME_LEN:
        raise PersonaImportError(f"人格名字最多 {MAX_NAME_LEN} 个字，当前 {len(name)} 个字。")
    for char in name:
        if char.isspace():
            raise PersonaImportError("人格名字不能有空格或换行。")
        if char in ILLEGAL_NAME_CHARS or (char.isascii() and not char.isprintable()):
            raise PersonaImportError('人格名字不能包含 / \\ : * ? " < > | 这些符号。')
    if name.lower() in {prefix.lower() for prefix in CORE_PREFIXES}:
        raise PersonaImportError("core 是命令前缀，不能当人格名字。")
    if name.lower() in RESET_WORDS:
        raise PersonaImportError(f"「{name}」留给「切换回默认人格」用，请换一个名字。")
    return name
