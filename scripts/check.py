"""Acceptance suite runner. Equivalent to `make check` on systems without GNU make."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence

TARGETS: dict[str, list[str]] = {
    "lint": ["uv", "run", "ruff", "check", "src", "tests"],
    "types": ["uv", "run", "mypy", "--strict", "src"],
    "test": ["uv", "run", "pytest", "tests/unit", "tests/integration", "-q"],
    "invariants": ["uv", "run", "pytest", "tests/invariants", "-q"],
    "e2e": ["uv", "run", "pytest", "tests/e2e", "-q"],
    "replicate": ["uv", "run", "pytest", "tests/replicate", "-q"],
    "check-live": ["uv", "run", "pytest", "tests/live", "-q", "-m", "live"],
}

ORDER: tuple[str, ...] = ("lint", "types", "test", "invariants", "e2e", "replicate", "check-live")


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    requested: list[str]
    if not args or args == ["check"]:
        requested = list(ORDER)
    else:
        requested = args
    for name in requested:
        if name not in TARGETS:
            print(f"unknown target: {name}", file=sys.stderr)
            return 2
        cmd = TARGETS[name]
        print(f"==> {name}: {' '.join(cmd)}")
        result = subprocess.run(cmd, check=False)
        if result.returncode != 0:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
