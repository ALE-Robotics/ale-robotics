"""Guard test pinning the frozen hidden shifts and hardened grader of falling_part_catch_mobile_dual_arm."""
import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks/arm/falling_part_catch_mobile_dual_arm"
PINS = {
    "tests/hidden/shifts.json": "7d925103abcf3d09a966d00bbdc28a6e7f820f2ec7872d804e169b893c8ec8bd",
    "tests/hidden/shift_selection.json": "f00f41f90eaf4312857b840ddfc8a230bd1aa3532cb7ca4b56f66d623bd14999",
    "tests/verify.py": "be3fd8eace4e297ec791a25cd349647e4ae494ec86368cc1440dd94580796d6a",
    "tests/cell_server.py": "7df4148f1012c8a5da8f4bfc94cefba27da873a4fcb81db8030a23d4d6f714b4",
    "tests/cell_env.py": "444e1b697577426f6d6753fb1ca7eb7e411582cfddc8766c3181a8412bf01772",
    "tests/shift.py": "aab9d94b507cf8862bc380a3a13d6137afec59959af2369706a3baea4f912e4a",
    "tests/sim_client.py": "0cadaf7596feae4cb11af0b64f331e38e01812935822a7eb4d6062e2c7e351ea",
    "tests/nonet_exec.py": "f959b15c69a01e60a79c6f3c2cf83e8b84e40e061dc038d78b1e1e30746c96fc",
    "tests/oracle_token.sha256": "4fcae5950aa45208eba00fad72e0efa934d15171ff0aa88889005eae47036401",
}


def test_hidden_set_and_grader_pins():
    for rel, expected in PINS.items():
        actual = hashlib.sha256((TASK / rel).read_bytes()).hexdigest()
        assert actual == expected, f"{rel} changed: {actual} != {expected}"


def test_no_leaked_seeds_in_anchor_and_physical_grasp():
    shifts = json.loads((TASK / "tests/hidden/shifts.json").read_text())
    assert isinstance(shifts.get("salt"), int) and shifts["salt"] > 0
    assert len(shifts.get("seeds", [])) == 6
    anchor_text = (TASK / "tests/anchor.json").read_text()
    for seed in shifts["seeds"]:
        assert str(seed) not in anchor_text
    env_text = (TASK / "tests/cell_env.py").read_text()
    assert 'robot_cfg["grasping_mode"] = "physical"' in env_text
    assert 'grasping_mode"] = "assisted"' not in env_text
