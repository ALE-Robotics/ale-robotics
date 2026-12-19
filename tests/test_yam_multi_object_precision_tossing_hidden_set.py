"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/yam_multi_object_precision_tossing"
PINS = {
    "environment/arena.py": "23352b6c62e9fe9d15514c388614fbdaa5e842a94a5798fc4ec1408cb4d00484",
    "environment/arena_episode.py": "5ae46fc6c948d66acfe41ecb467cff7dd1b258ced87eaf52104867c5dcf5aff9",
    "environment/finger-hulls.json": "83857f0bbbd397f342ee4e69065958163e0eae91a3aaaa01dce5c2380ed5b0fb",
    "environment/rgbd_sensor.py": "b1ca2216338fb1a0579d1ccefca0a5527c8655779a4342148875553428ec8f21",
    "environment/station.py": "c38498d8c12a0a779a60e01bd96dc4264b3ed6d76356ddfa1cce4d501f40ab9c",
    "environment/station_precision.py": "f1596c1c25210058b4d749d5f5f34b5b00b16deaa5293192c92720a75180eb1d",
    "environment/workcell.py": "2aba2bd1b9e6f119a41a33ecc9ec7ed75db1759e234d6565a9b847f32ccc69cc",
    "tests/conftest.py": "fa65f00ecf6ebf0ac6452521a3bb63fc211ccde8643debbc0b84a249382161d2",
    "tests/controller_numerics.py": "75d6df5a751f32b379a9c59ef09cd9b950632cea7b20dfe84a8def2a38c3d042",
    "tests/grader_config.json": "1734e580df2285a31b71d7657b980dc8966756127208a82ee9fd917e9759a537",
    "tests/hidden/admission.json": "22bf6802f4661f1708c78b3517e787a480047f46f2e68a007a2194446a73af01",
    "tests/hidden/candidates.json": "f14df6418806682d58561b92e32df0f06c613f482620d0549363a54a65c2fd43",
    "tests/hidden/episodes.json": "57dc1dc9ca35134e8279280c8530d2390969f7978535b84c692f1a0dfea6bafb",
    "tests/hidden/initial_rehearsal.json": "477a58d2148b00f8f80b3381b044fe8994be011a056fdab9cb562e6d7a434ead",
    "tests/hidden/oracle_token.sha256": "ebe92053ca396445b83848166eab99d2ad57671df9047184e611f854b978f4b6",
    "tests/hidden/rehearsal.json": "385e88dda7dafec883330d71c3138e966106c4a1d364d907c56225847ad1809f",
    "tests/isolated_solver.py": "db7275844d7ae61a0a3bbef4841dd0064ff4e746887f54a571b80241afac1b5a",
    "tests/nonet_exec.py": "0f14c243112dff37bfdb3f9527138f69678be633c48fbaaf75019ea91bd1c90f",
    "tests/numerics.json": "aa331b79692a932ea6b30a2c4359feecef78a0878e5844b262b64086fb6727af",
    "tests/numerics_check.py": "57f35ee3155f190b45bb021815d565ed98f78644d1bb6dd7c3961b406730581f",
    "tests/reference.py": "63f01fdd1be4683bd7c5ae1b08fc3d3e05b558bddec58192ed9e235dcac35295",
    "tests/reference_manifest.json": "fa63c9ebcd9c4387897df71c353164d0ce7790b7f2c5d275623c0d1cbb39944a",
    "tests/review/initial_selection_rule.md": "899b7a6122c67e09965580eb9b30c998cacef75b060c6d574ea2947ceb0a1111",
    "tests/review/selection_rule.md": "ab0e84cb867179445ff593ee0f3ab28ddae3ccf871e9939b1707ebdcf83a2a5e",
    "tests/scoring.py": "202f4f354451e411295df0501b6438b09bb0c13586656eb9f2d3001eee211047",
    "tests/verify.py": "47849e0233f6f0cd572b88154304e781dce6fc8f00d81cd8f60a06eae9e4ddaa",
}


def _check_panel(task):
    for name, digest in PINS.items():
        p = task / name
        assert not p.is_symlink(), name
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, name
    rule = task / "tests/review/selection_rule.md"
    rule_hash = hashlib.sha256(rule.read_bytes()).hexdigest()
    cfg = json.loads((task / "tests/grader_config.json").read_text())
    release = json.loads((task / "tests/hidden/episodes.json").read_text())["pairs"]
    admission = json.loads((task / "tests/hidden/admission.json").read_text())
    rehearsal = json.loads((task / "tests/hidden/rehearsal.json").read_text())
    pool = json.loads((task / "tests/hidden/candidates.json").read_text())
    assert pool["rule_sha256"] == rehearsal["rule_sha256"] == admission["rule_sha256"] == rule_hash
    assert pool["rule_commit"] == rehearsal["rule_commit"] == admission["rule_commit"]
    assert len(release) == cfg["episodes"] == admission["n"] == 64
    rows = pool["draws"]
    combined = rows + rehearsal["draws"]
    combined += json.loads((task / "tests/hidden/initial_rehearsal.json").read_text())["draws"]
    assert len({r["features"]["geometry"] for r in combined}) == len(combined)
    assert len({r["seed"] for r in combined}) == len(combined)
    eligible = [r["index"] for r in rows if r["reason"] == "within quota"]
    assert eligible == [i for x in admission["outcomes"] for i in x["draws"]]
    kept = []
    counts = {}
    for outcome in admission["outcomes"]:
        indices = outcome["draws"]
        cell = rows[indices[0] - 1]["features"]["count"]
        quota = 64
        take = outcome["admitted"] and counts.get(cell, 0) < quota
        assert take == outcome["kept"]
        if take:
            counts[cell] = counts.get(cell, 0) + 1
            values = [rows[i - 1]["seed"] for i in indices]
            kept.append(values)
    assert release == kept
    assert len(counts) == 1 and set(counts.values()) == {quota}


def test_fixed_evaluation_set():
    _check_panel(TASK)
