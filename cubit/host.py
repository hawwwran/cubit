"""Running commands on the host, from a Flatpak sandbox or straight from a checkout.

Claude Code is installed on the host, so inside the sandbox every command goes
through `flatpak-spawn --host`. No GTK here.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional, Sequence

_SANDBOX_MARKER = "/.flatpak-info"


def is_sandboxed() -> bool:
    return os.path.exists(_SANDBOX_MARKER)


def host_cmd(cmd: Sequence[str], env: Optional[Dict[str, str]] = None, cwd: str = "") -> List[str]:
    """argv that runs `cmd` on the host with `env` added, in `cwd`.

    `--watch-bus` ends the host command when this app goes away, so a crash never
    leaves an agent working on its own.
    """
    if is_sandboxed():
        argv = ["flatpak-spawn", "--host", "--watch-bus"]
        if cwd:
            argv.append(f"--directory={cwd}")
        return [*argv, *(f"--env={k}={v}" for k, v in (env or {}).items()), *cmd]
    argv = ["env"]
    if cwd:
        argv.append(f"--chdir={cwd}")
    return [*argv, *(f"{k}={v}" for k, v in (env or {}).items()), *cmd]
