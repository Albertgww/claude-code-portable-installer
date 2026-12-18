"""Pre-set Claude Code's first-run choices so the theme screen is skipped.

Only adds keys that are missing from Claude Code's global config file; it never
changes or removes existing values. Login is handled separately (and the login
method screen is skipped by `claude auth login --claudeai`). The per-folder
"do you trust this folder?" safety prompt is intentionally left alone.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from . import paths

log = logging.getLogger(__name__)

DEFAULTS = {"theme": "dark", "hasCompletedOnboarding": True}


def config_file() -> Path:
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    if override:
        return Path(override) / ".claude.json"
    return paths.home() / ".claude.json"


def ensure_first_run_defaults(defaults: dict | None = None) -> bool:
    """Add missing first-run keys. Returns True if the file was changed."""
    wanted = DEFAULTS if defaults is None else defaults
    target = config_file()
    data: dict = {}
    if target.exists():
        try:
            data = json.loads(target.read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError) as exc:
            # Never overwrite a file we can't parse.
            log.warning("Not touching %s: %s", target, exc)
            return False
        if not isinstance(data, dict):
            return False
    changed = False
    for key, value in wanted.items():
        if key == "hasCompletedOnboarding":
            if data.get(key) is not True:
                data[key] = True
                changed = True
        elif key not in data:
            data[key] = value
            changed = True
    if not changed:
        return False
    tmp = target.with_name(target.name + ".tmp-portable")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    log.info("Set first-run defaults in %s", target)
    return True
