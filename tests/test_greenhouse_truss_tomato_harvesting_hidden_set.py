"""Detect changes to the registered inputs, selection code and generation rules."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm/greenhouse_truss_tomato_harvesting"
FROZEN = {
    "tests/hidden/rows.json": "d31c6c4590d93a23287fd8d978b636dee08d8310b6c63a9060e81dcb760c4346",
    "tests/hidden/selection.json": "ecdddd25ea4aa199c76fbebf7ee8b0a63deb46435fec589cde06e52641c439e5",
    "tests/review/select_set.py": "fc9e1d97343940a56861e4e76a8d3bc4563e8ea469d8f6258727d370e3aff8df",
    "tests/rowcell/farm.py": "95fa726befa522b43f7ba38a75a3a49f013e5882488cde762d351811b4b9fe5b",
    "environment/commission_service/dev_rows.json": "6fcc6b4307e454cd81739eb8499dda8f7674638e040531f2d1c65355c9eeb42e",
}


def test_frozen_inputs():
    for path, expected in FROZEN.items():
        assert hashlib.sha256((TASK / path).read_bytes()).hexdigest() == expected, path


def test_distinct_instances():
    hidden = json.loads((TASK / "tests/hidden/rows.json").read_bytes())["rows"]
    practice = json.loads((TASK / "environment/commission_service/dev_rows.json").read_bytes())["rows"]
    seeds = {unit["seed"] for unit in hidden}
    assert len(hidden) == len(seeds) == 6
    assert seeds.isdisjoint(unit["seed"] for unit in practice)
