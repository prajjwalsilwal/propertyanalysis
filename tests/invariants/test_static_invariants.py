from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
TESTS = ROOT / "tests"
BASELINE = TESTS / "baselines" / "inv7.json"

BARE_EXCEPT = ("except:", "except Exception: pass", "except Exception:\n    pass")


def _iter_py(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py") if ".venv" not in p.parts)


def test_inv8_no_swallowed_exceptions() -> None:
    offenders: list[str] = []
    for path in _iter_py(SRC):
        text = path.read_text(encoding="utf-8")
        if "except Exception: pass" in text or "except:" in text.replace("except Exception", "EXCEPT_E"):
            # Detect bare except: (no type) via AST
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler) and node.type is None:
                    offenders.append(f"{path}: bare except")
                if (
                    isinstance(node, ast.ExceptHandler)
                    and isinstance(node.type, ast.Name)
                    and node.type.id == "Exception"
                    and len(node.body) == 1
                    and isinstance(node.body[0], ast.Pass)
                ):
                    offenders.append(f"{path}: except Exception: pass")
    assert offenders == []


def test_inv10_no_magic_numbers_in_adapters() -> None:
    adapters = SRC / "deal_engine" / "adapters"
    if not adapters.is_dir():
        return
    offenders: list[str] = []
    for path in _iter_py(adapters):
        if path.name in {"protocol.py", "registry.py", "__init__.py"}:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                if abs(node.value) > 1000:
                    offenders.append(f"{path}:{node.lineno} literal {node.value}")
    assert offenders == []


def _count_tests() -> tuple[int, int]:
    files = sorted(p for p in TESTS.rglob("test_*.py"))
    asserts = 0
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                asserts += 1
    return len(files), asserts


def test_inv7_test_counts_never_decrease() -> None:
    import json

    files, asserts = _count_tests()
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert files >= int(baseline["test_files"])
    assert asserts >= int(baseline["assertions"])
    assert files >= 1
    assert asserts >= 1
