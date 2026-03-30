"""
legacysafe.config_store — Persistent CLI configuration (project directory, etc.)

Saved to: ~/.legacysafe/config.json
"""
from __future__ import annotations

import json
from pathlib import Path

_CONFIG_DIR  = Path.home() / ".legacysafe"
_CONFIG_FILE = _CONFIG_DIR / "config.json"


def _load() -> dict:
    if _CONFIG_FILE.exists():
        try:
            return json.loads(_CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save(data: dict) -> None:
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ── Public API ────────────────────────────────────────────────────────────────

def set_project_dir(path: str | Path) -> Path:
    """Persist the project directory. Returns the resolved absolute path."""
    resolved = Path(path).resolve()
    if not resolved.is_dir():
        raise NotADirectoryError(f"Not a directory: {resolved}")
    data = _load()
    data["project_dir"] = str(resolved)
    _save(data)
    return resolved


def get_project_dir() -> Path | None:
    """Return the saved project directory, or None if not set."""
    data = _load()
    raw = data.get("project_dir")
    if raw:
        p = Path(raw)
        if p.is_dir():
            return p
    return None


def config_file_path() -> Path:
    return _CONFIG_FILE
