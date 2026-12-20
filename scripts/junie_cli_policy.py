"""Per-run Junie Action Allowlist policies for headless automation."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


class PolicyError(Exception):
    """The runner cannot safely install the requested Junie policy."""


def readonly_allowlist(read_paths: list[Path] | None = None) -> dict[str, Any]:
    read_rules = [
        {"prefix": str(path.resolve()), "action": "allow"} for path in read_paths or []
    ]
    return {
        "allowReadonlyCommands": False,
        "rules": {
            "fileEditing": {"rules": [{"pattern": "**", "action": "ask"}]},
            "executables": {"rules": [{"pattern": "**", "action": "ask"}]},
            "mcpTools": {"rules": []},
            "readOutsideProject": {"rules": read_rules},
            "readSecretFile": {"rules": []},
        },
    }


def install_readonly_allowlist(read_paths: list[Path] | None = None) -> Path:
    home_value = os.environ.get("HOME")
    if not home_value:
        raise PolicyError("Junie runner home is not configured")
    allowlist_path = Path(home_value) / ".junie" / "allowlist.json"
    if allowlist_path.exists():
        raise PolicyError("Unexpected Junie allowlist already exists on the runner")
    allowlist_path.parent.mkdir(parents=True, exist_ok=True)
    allowlist_path.write_text(
        json.dumps(readonly_allowlist(read_paths), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    allowlist_path.chmod(0o600)
    return allowlist_path
