from __future__ import annotations

from pathlib import Path

import yaml

from deal_engine.types import MarketConfig


def default_markets_dir() -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "config" / "markets"
        if candidate.is_dir():
            return candidate
    return Path.cwd() / "config" / "markets"


def load_market(market_id: str, *, markets_dir: Path | None = None) -> MarketConfig:
    directory = markets_dir or default_markets_dir()
    path = directory / f"{market_id}.yaml"
    if not path.is_file():
        msg = f"market config not found: {path}"
        raise FileNotFoundError(msg)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        msg = f"market config must be a mapping: {path}"
        raise ValueError(msg)
    return MarketConfig.model_validate(raw)


def list_markets(*, markets_dir: Path | None = None) -> list[str]:
    directory = markets_dir or default_markets_dir()
    if not directory.is_dir():
        return []
    return sorted(p.stem for p in directory.glob("*.yaml"))
