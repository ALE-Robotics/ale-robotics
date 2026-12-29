"""Guard checks for grommet_curtain_threading_and_installation hidden set and grader isolation."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks/arm/grommet_curtain_threading_and_installation"


def test_hidden_episodes_and_public_scene_isolation():
    hidden = json.loads((TASK / "tests/hidden/episodes.json").read_text())
    episodes = hidden.get("episodes", [])
    assert len(episodes) >= 2
    for ep in episodes:
        assert isinstance(ep.get("seed"), int) and ep["seed"] > 0
        assert abs(ep["dx"]) + abs(ep["dy"]) >= 0.04
        assert abs(ep["rod_dyaw"]) >= 0.02
    public_scene = (TASK / "environment/mujoco_scene.py").read_text()
    assert "def privileged_state" not in public_scene
    assert "privileged=False" not in public_scene


def test_hardened_grader_and_scoring():
    assert (TASK / "tests/nonet_exec.py").is_file()
    assert (TASK / "tests/eval_scene.py").is_file()
    offline_verify = TASK / "tests/offline_verify.py"
    verify_text = (offline_verify if offline_verify.is_file() else TASK / "tests/verify.py").read_text()
    for needle in ("GuardedSolver", "egress_self_test", "ProbeLock", "VerifierDeadline", "settle_steps"):
        assert needle in verify_text
    if offline_verify.is_file():
        assert (TASK / "tests/online.json").is_file()
        assert (TASK / "tests/anchor_offline.json").is_file()
        assert (TASK / "tests/anchor_online.json").is_file()
        assert (TASK / "tests/curtain_session.py").is_file()
        dual_verify_text = (TASK / "tests/verify.py").read_text()
        assert "dual_mode_score" in dual_verify_text
        assert "offline_verify.py" in dual_verify_text
    scoring_text = (TASK / "tests/curtain_scoring.py").read_text()
    assert "correct_mask" in scoring_text
    assert "0.4 * frac" in scoring_text
    robot_text = (TASK / "environment/mujoco_robot.py").read_text()
    assert "_robot_bodies" in robot_text
