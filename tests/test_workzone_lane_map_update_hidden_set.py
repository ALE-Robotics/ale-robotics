"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/ground/workzone_lane_map_update"
PINS = {
    "environment/setup/access.py": "17a039ff7abf78308814dadb30dcc4e2e3c62e77583d9f08fac346d17f14bf61",
    "environment/setup/detour.py": "0f351f9eb7d7511381648429fa3a248178909d6e6b92ee93e9351ef3320dd3f8",
    "environment/setup/expert.py": "5c198583d76a84c0ddb4bed9441b9fd09a89fff50f606d30ea240ea7905be088",
    "environment/setup/generate.py": "de9d7570dfe60fcedc7ddda8b75119ff1d171c277b2a6ccd5c7de11e540986ef",
    "environment/setup/geometry.py": "f089c8c7463965e2993ab971f92de8489ee4be9f87741daad4e723a8a8fe0364",
    "environment/setup/independent.py": "7f2a891d2ae6c194e50fa35e9338c097e761626b865bfd58b2a9a109cda1053c",
    "environment/setup/island.py": "75b94319f64efe56b327aca92ad40265a3a4370a7b25281be61dfb260d06dcbe",
    "environment/setup/render.py": "674e8d8fcb7b05162a0b6ee24ced6cf887fa5c3f7a753a1f910a65bb42e516c7",
    "environment/setup/roadview.py": "11df99cda9ceeb2f5c2977cdf7e57623fc324b15e68a9e737cde924531cad9f6",
    "environment/setup/survey_draw.txt": "6e8c9af00e1561920adb023ef246efa3a09b2c71c1bb92e549e9e15dcf653245",
    "solution/access.py": "17a039ff7abf78308814dadb30dcc4e2e3c62e77583d9f08fac346d17f14bf61",
    "solution/detour.py": "0f351f9eb7d7511381648429fa3a248178909d6e6b92ee93e9351ef3320dd3f8",
    "solution/expert.py": "5c198583d76a84c0ddb4bed9441b9fd09a89fff50f606d30ea240ea7905be088",
    "solution/generate.py": "de9d7570dfe60fcedc7ddda8b75119ff1d171c277b2a6ccd5c7de11e540986ef",
    "solution/geometry.py": "f089c8c7463965e2993ab971f92de8489ee4be9f87741daad4e723a8a8fe0364",
    "solution/independent.py": "7f2a891d2ae6c194e50fa35e9338c097e761626b865bfd58b2a9a109cda1053c",
    "solution/island.py": "75b94319f64efe56b327aca92ad40265a3a4370a7b25281be61dfb260d06dcbe",
    "solution/render.py": "674e8d8fcb7b05162a0b6ee24ced6cf887fa5c3f7a753a1f910a65bb42e516c7",
    "solution/roadview.py": "11df99cda9ceeb2f5c2977cdf7e57623fc324b15e68a9e737cde924531cad9f6",
    "solution/survey_draw.txt": "6e8c9af00e1561920adb023ef246efa3a09b2c71c1bb92e549e9e15dcf653245",
    "tests/access.py": "17a039ff7abf78308814dadb30dcc4e2e3c62e77583d9f08fac346d17f14bf61",
    "tests/detour.py": "0f351f9eb7d7511381648429fa3a248178909d6e6b92ee93e9351ef3320dd3f8",
    "tests/expert.py": "5c198583d76a84c0ddb4bed9441b9fd09a89fff50f606d30ea240ea7905be088",
    "tests/generate.py": "de9d7570dfe60fcedc7ddda8b75119ff1d171c277b2a6ccd5c7de11e540986ef",
    "tests/geometry.py": "f089c8c7463965e2993ab971f92de8489ee4be9f87741daad4e723a8a8fe0364",
    "tests/grader_config.json": "3321748bae797a29d6191fc344b926d1cc30a85564284d87090ff6b781fdbbe3",
    "tests/independent.py": "7f2a891d2ae6c194e50fa35e9338c097e761626b865bfd58b2a9a109cda1053c",
    "tests/island.py": "75b94319f64efe56b327aca92ad40265a3a4370a7b25281be61dfb260d06dcbe",
    "tests/render.py": "674e8d8fcb7b05162a0b6ee24ced6cf887fa5c3f7a753a1f910a65bb42e516c7",
    "tests/review/admission.json": "aed9f569785124e07fc909b4885d15ff14004a78ef1d17928259fa7f4f6ea045",
    "tests/review/draw.json": "e3b8ebb6477928e73a2d4fc2b5e1f3edb72c9a74282257174097e24a753831ca",
    "tests/review/rehearsal.json": "8e21262866a13ba95524f666fca158da7d510f193159b315fdb5926dedc26271",
    "tests/review/selection_rule.md": "35a7d4c3d3dbf074879634f7dde45173ba170f331aaedad9ea1a28eb470c50ea",
    "tests/roadview.py": "11df99cda9ceeb2f5c2977cdf7e57623fc324b15e68a9e737cde924531cad9f6",
    "tests/score.py": "48d6d0d40bb25c79414484d164a2ed46201979f924c31652f4ab1bca274e0698",
    "tests/survey_draw.txt": "6e8c9af00e1561920adb023ef246efa3a09b2c71c1bb92e549e9e15dcf653245",
    "tests/verify.py": "42d9faba57cd1b2ea9dd0de03f98b882f368c8ba5585dda421aa3dc8fd05af43",
}


def _check_panel(task):
    for name, digest in PINS.items():
        p = task / name
        assert not p.is_symlink(), name
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, name
    rule = task / "tests/review/selection_rule.md"
    rule_hash = hashlib.sha256(rule.read_bytes()).hexdigest()
    cfg = json.loads((task / "tests/grader_config.json").read_text())
    record = json.loads((task / "tests/review/admission.json").read_text())
    assert record["rule_sha256"] == rule_hash
    assert record["distinct_roads"] == 30 and record["n"] == 15
    draw = json.loads((task / "tests/review/draw.json").read_text())
    rehearsal = json.loads((task / "tests/review/rehearsal.json").read_text())
    assert draw["rule_sha256"] == rehearsal["rule_sha256"] == rule_hash
    assert draw["key"] != rehearsal["key"]
    for folder in ("environment/setup", "solution", "tests"):
        assert (task / folder / "survey_draw.txt").read_text() == draw["key"] + "\n"
    assert record["outcomes"][0]["counts"] == {"changed": 10, "unchanged": 5}


def test_fixed_evaluation_set():
    _check_panel(TASK)
