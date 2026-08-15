"""Load versioned underwriting thresholds from config/underwrite/thresholds.yaml."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


def default_thresholds_path() -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "config" / "underwrite" / "thresholds.yaml"
        if candidate.is_file():
            return candidate
    return Path.cwd() / "config" / "underwrite" / "thresholds.yaml"


@lru_cache(maxsize=4)
def load_thresholds(path: Path | None = None) -> dict[str, Any]:
    target = path or default_thresholds_path()
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        msg = f"thresholds must be a mapping: {target}"
        raise ValueError(msg)
    return raw
