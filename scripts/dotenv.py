"""Minimal local compatibility shim for python-dotenv.

This implements only the subset needed by this skill:
    load_dotenv(dotenv_path=..., override=False)
"""

from __future__ import annotations

import os
from pathlib import Path


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def load_dotenv(dotenv_path=None, override: bool = False) -> bool:
    path = Path(dotenv_path) if dotenv_path else Path(".env")
    if not path.exists():
        return False

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = _strip_quotes(value.strip())
        if not key:
            continue
        if not override and key in os.environ:
            continue
        os.environ[key] = value

    return True
