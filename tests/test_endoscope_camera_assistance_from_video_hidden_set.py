"""Check the exact evaluation inputs without importing the simulator."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "surgical" / "endoscope_camera_assistance_from_video"
PINS = {
    "environment/commission_service/commission_procedures.json": "22bb795257c7b2575932b96d1b9eb4593c758cbc02315ddca2f83fc6bab97e91",
    "environment/commission_service/dev_procedures.json": "ca60e94a3d1074b582fade8c19e4156742243be31f81c5fded244277e110a0ee",
    "tests/endosim/looks.py": "fc6751d503d06f4a82ef33a83da0763e6d06fc5b5e74d99ef50b1d6401d14f58",
    "tests/endosim/model.py": "ac9a4c702546a8795aa6f446218f40a4395b01a06b20c8ea3d28c77ed6d711ba",
    "tests/endosim/procedure.py": "d0383c7c82c12bf18f8018517bd299143c518d0b6055a5ab66f3e6af8fbe351e",
    "tests/endosim/tissue.py": "7caa430342a297ca753b8df6c8d76c3135392c6581f61eed416423f7578124a6",
    "tests/hidden/procedures.json": "72186f5d0da2af20397273319d6eff6809b5fc346528ee052f1e253eb31ef6aa",
    "tests/hidden/selection.json": "6dc9e01247d2fd7f80335b270eaf40164fbdfa3d494befb17b6f1e9a417a4836",
    "tests/review/draw_rigs.py": "1a8b67da48e8f697d0282a0ff938c3c31c550e8765f7ef96f14cb395e1bd29e0",
    "tests/review/draw_v3.py": "494ff998a93c51730ca43c3f854b77657b4e43a505be15fb481e40737a8fd9f6",
    "tests/review/draw_v4.py": "7769bb4159343c68ce99bfa1d5ca9b1afdcb5b5dca8fe5f573afebd2e077aa9a",
    "tests/review/make_sets.py": "415bb1b21b5138fdb49cc6f93b7594df98432768b2e616742035350aea254df5",
}


def _check_panel(task):
    for name, digest in PINS.items():
        path = task / name
        assert not path.is_symlink(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, name
    hidden = json.loads((task / "tests/hidden/procedures.json").read_text())
    assert hidden["steps"] == 800 and len(hidden["procedures"]) == 12
    rows = hidden["procedures"][:]
    for pool in ("commission", "dev"):
        file = task / "environment/commission_service" / (pool + "_procedures.json")
        rows.extend(json.loads(file.read_text())["procedures"])
    assert len({item["seed"] for item in rows}) == len(rows) == 32
    assert len({json.dumps(item["factors"]["unit"], sort_keys=True) for item in rows}) == len(rows)


def test_fixed_evaluation_set():
    _check_panel(TASK)
