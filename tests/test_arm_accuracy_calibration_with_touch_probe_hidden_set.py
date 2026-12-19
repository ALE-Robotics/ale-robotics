"""Guard the shipped panel and source bytes. This documents continuity, not selection dates."""
import json
from hashlib import sha256
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm/arm_accuracy_calibration_with_touch_probe"
PINS = {
    "tests/review/panel.py": "737ddd7c9e2536fe0fe60b17a4dc12761a4a4fc52b02cefa1260e99da8ffd40a",
    "tests/verify.py": "714f1d9b5417734470a66bc8f071e075a2623a0d43deb497dafcf9bf1fa85890",
    "tests/grader_config.json": "c2dff5101f26c7ee62dbeedb335c36f18250288dbb54bf21fe629d03ea5a7f63",
    "solution/solve.sh": "529a4f5f5f7e1dbb24e14a7941cf2d6c4254305f4852610dd5940ee3b6dbb6ba",
    "tests/review/check_bores.py": "e4cf143950c6459df3fb4cb0993125142ed83cc49f69ba75d164c4df0083e1d5",
    "tests/hidden/selection.json": "75b9a025b503a45014f60fee5613d7287e9dcb3c032164289b2abdeb67ac315e",
    "tests/read_unit.py": "cea913d89384d40d5ff992744622150c2193149cdf0ce5d9c343ed5c8da36824",
    "tests/arm_model.py": "c928ddc5b66cea86ba100fb073cd0d73c5b72499034799140e3403f37fa751fd",
    "tests/calib_cell.py": "30aa0527e93eb051f05b5b5cc087162377e2c0cc4aa8c7069b47d00c2c5b45a7",
    "tests/cell_camera.py": "a6dad781a38851d1e9af8165c9eae6fb38fa014f7687e69447ed43452b41e4f7",
    "tests/cell_data.py": "58f964b82e70de3b8736dd620b7cf02451ab576929c52c6e02ed8d77427088c9",
    "tests/submission_format.py": "34469b84f2d9f9fe6233250169e5a77188671da209983477741abc187f43f6b0",
    "tests/hidden/units.json": "4f9e5cbc8deb6d1f0c22f4b370130e1924d7b025f108a2a96bce3ffe0f901a4a",
    "solution/calibrate/plate_job.py": "0e1cf4bfc8a05567fd0f4f5f435a0a94f6ae39792f1525d4c9cdf6128229341c",
    "solution/calibrate/reference.py": "01c4b58072c7bc846ec25bcf7148cfb8dc971ca4c004ab23c384cfdfd81b9125",
    "solution/calibrate/requal.py": "45358a37e5f8673c0bec89fbdb6fadeed55f902961109d95d12ffe1bbf6a2e86",
    "solution/calibrate/run.py": "7406498a330659154c6f0dc6b1e00256dec95ca75f6cafa38bb0744297471644",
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
    pool = json.loads((hidden / "selection.json").read_bytes())["ordered_pool"]
    assert units["graded"] == {f"u{i + 1}": seed for i, seed in enumerate(pool)}
    assert all(1_000_000 <= seed < (1 << 53) for seed in pool)


def test_arm_accuracy_calibration_with_touch_probe_hidden_set():
    check_panel(TASK)
