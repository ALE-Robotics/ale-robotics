"""Verify byte-identity between offline tests/ and online cell/ copies and service.json digests."""
import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[2]
CELL_FILES = ("curtain_scoring.py", "curtain_session.py", "eval_scene.py", "grader_config.json")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_online_cell_matches_tests():
    tests_dir = TASK / "tests"
    cell_dir = TASK / "environment" / "setup" / "online" / "cell"
    service = json.loads((TASK / "environment" / "setup" / "online" / "service.json").read_text())
    expected = service["cell_sha256"]
    assert set(expected) == set(CELL_FILES)
    for name in CELL_FILES:
        t_file = tests_dir / name
        c_file = cell_dir / name
        assert t_file.read_bytes() == c_file.read_bytes(), f"{name} differs between tests/ and online/cell/"
        assert _sha256(c_file) == expected[name], f"{name} sha256 mismatch in service.json"
