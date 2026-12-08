"""让插件源码与 gsuid_core 都可导入。"""

import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_REPO_ROOT = _HERE.parents[4]
_PLUGIN_ROOT = _HERE.parents[1]

for entry in (str(_REPO_ROOT), str(_PLUGIN_ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)
