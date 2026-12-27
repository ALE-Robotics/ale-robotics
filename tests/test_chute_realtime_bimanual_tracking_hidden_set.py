"""Guard checks for chute_realtime_bimanual_tracking hidden shifts and grader isolation."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks/arm/chute_realtime_bimanual_tracking"


def test_hidden_shifts_salted_and_physical_grasp():
    shifts = json.loads((TASK / "tests/hidden/shifts.json").read_text())
    assert isinstance(shifts.get("salt"), int) and shifts["salt"] > 0
    assert len(shifts.get("seeds", [])) == 6
    anchor_text = (TASK / "tests/anchor.json").read_text()
    for seed in shifts["seeds"]:
        assert str(seed) not in anchor_text
    env_text = (TASK / "tests/cell_env.py").read_text()
    assert 'robot_cfg["grasping_mode"] = "physical"' in env_text
    assert 'grasping_mode"] = "assisted"' not in env_text
    server_text = (TASK / "tests/cell_server.py").read_text()
    assert "compare_digest" in server_text
    assert "assisted=False" in server_text


def test_nonet_exec_and_verify_hardening():
    assert (TASK / "tests/nonet_exec.py").is_file()
    verify_text = (TASK / "tests/verify.py").read_text()
    assert "GuardedSolver" in verify_text
    assert "egress_self_test" in verify_text
    assert "VerifierDeadline" in verify_text
    assert "O_NOFOLLOW" in verify_text
    assert "nonet_exec.py" in verify_text
