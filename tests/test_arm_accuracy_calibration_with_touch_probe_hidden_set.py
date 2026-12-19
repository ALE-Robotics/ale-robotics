"""Guard the shipped panel and source bytes. This documents continuity, not selection dates."""
import json
from hashlib import sha256
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm/arm_accuracy_calibration_with_touch_probe"
PINS = {
    "tests/arm_model.py": "c928ddc5b66cea86ba100fb073cd0d73c5b72499034799140e3403f37fa751fd",
    "tests/calib_cell.py": "30aa0527e93eb051f05b5b5cc087162377e2c0cc4aa8c7069b47d00c2c5b45a7",
    "tests/cell_camera.py": "a6dad781a38851d1e9af8165c9eae6fb38fa014f7687e69447ed43452b41e4f7",
    "tests/cell_data.py": "58f964b82e70de3b8736dd620b7cf02451ab576929c52c6e02ed8d77427088c9",
    "tests/submission_format.py": "34469b84f2d9f9fe6233250169e5a77188671da209983477741abc187f43f6b0",
    "tests/hidden/units.json": "ef7fc9880d2fff1a4557b15b66f3c0da10dda6180ef6ff3a45195afd9dad9fe0",
    "solution/calibrate/plate_job.py": "0e1cf4bfc8a05567fd0f4f5f435a0a94f6ae39792f1525d4c9cdf6128229341c",
    "solution/calibrate/reference.py": "01c4b58072c7bc846ec25bcf7148cfb8dc971ca4c004ab23c384cfdfd81b9125",
    "solution/calibrate/requal.py": "45358a37e5f8673c0bec89fbdb6fadeed55f902961109d95d12ffe1bbf6a2e86",
    "solution/calibrate/run.py": "cfb372d9a106b2287f48f51433cc76c74bc36d921abd9b9420028534b3db8824",
}


def check_panel(task):
    for name, expected in PINS.items():
        assert sha256((task / name).read_bytes()).hexdigest() == expected
    lab = task / "environment/setup/lab"
    hidden = task / "tests/hidden"
    for name in ("arm_model.py", "cell_data.py", "submission_format.py", "calib_cell.py", "cell_camera.py"):
        assert (lab / name).read_bytes() == (task / "tests" / name).read_bytes()
    for name in ("arm_model.py", "cell_data.py", "submission_format.py"):
        assert (task / "environment/setup/payload" / name).read_bytes() == (task / "tests" / name).read_bytes()
    assert (hidden / "units.json").read_bytes() == (lab / "units.json").read_bytes()
    units = json.loads((hidden / "units.json").read_bytes())
    assert len(units["graded"]) == len(set(units["graded"].values())) == 6
    assert set(units["graded"].values()).isdisjoint(units["practice"].values())


def test_arm_accuracy_calibration_with_touch_probe_hidden_set():
    check_panel(TASK)
