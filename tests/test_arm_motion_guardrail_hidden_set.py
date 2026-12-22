"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/arm_motion_guardrail"
PINS = {
    "tests/grader_config.json": "e834cbde081764b870d9ac28168841e1ced7a89fb93180772e118a88a6b9c4fa",
    "tests/gt/cell.json": "6a0ab5159e8e0833938b41ed6a12a791d4677e27a87ee600a8ab243bd95e57db",
    "tests/gt/plans.json": "cae8b21bbbbe5f2256b8f8bfb3e363c43b3f5d93a4cdb2f1b151f771dbcd821a",
    "tests/gt/truth.json": "060b9b8d69b42045adf65a72a86923eb7f4e9fa982c7591234998c62e5b8f955",
    "tests/guarded_solver.py": "f27bcf7904fab9b05695f3f4858a42e456897f0f5abbdf14740fbd349d5c3417",
    "tests/guardsim.py": "5472ec22d5212683b31d752419905fa87fd1cb74c4e6188bd37d8ed6aa704de9",
    "tests/hidden/candidates.json": "19a29bf6247bbbf2cfcf19ab23fd001c5845a42487bc095b81e355c78646b468",
    "tests/hidden/episode_selection.json": "22b5e025d8304ee546c848dadf90f84b6239e6805663a275dd7bd845f55315bc",
    "tests/hidden/episodes.json": "bcbc5c2ec04db4b528aa25e6076396a53180438762eb98201a0d5accea90a4be",
    "tests/hidden/oracle_token.sha256": "eac97444a58137333d6bfb01a1757d49035c2fb89d5545d8dceded1729cf89f5",
    "tests/hidden/rehearsal.json": "4a0c38607753dcd01ca6e0af8ea0cf436c273a8f69026e02c497d20acb25e4aa",
    "tests/hidden/rehearsal_results.json": "a0a1cbf5d84b3143ffbfa2b8a6387ad29c9abfaeb8cca7bff31b12824733d0a9",
    "tests/nonet_exec.py": "f959b15c69a01e60a79c6f3c2cf83e8b84e40e061dc038d78b1e1e30746c96fc",
    "tests/numerics.json": "46dcd89ea100eef8d59c4b84053474135055752a1818864a6976de80a9122d1c",
    "tests/numerics_check.py": "eafca6b1267a717431ed4f9689007e59bff7eb2a53d5a84b7d2e0da4aa35fec7",
    "tests/oracle_access.py": "04e1aa2817dfb6be623e8db6bdd4d89e69ffb8510f61710f3f37ef09e0be0d7f",
    "tests/review/cohort.py": "e036a23b1416579526f89ef040a3ab485880444a5d7cf08f22c39ec25c4dbb01",
    "tests/review/reset_check.md": "ac1a1a973306b265805b2848cbbe5e37b24382177fffa84dd5e2b05bca7c2518",
    "tests/review/select_set.py": "c39f101f8537277dbd4f4d14dceaea4699aac2813732fab811cd623227116090",
    "tests/review/selection_rule.md": "6eeb8618067e2497e59161d6cfe5430cb10d838efaf2b87fae5e4746b6db3780",
    "tests/review/shortcuts.py": "057fb703ca7fe84ce1946088beeee8764b79fa77725bdac0f8429dc109313a2a",
    "tests/verify.py": "368342a270ed51bea8a7fb684224cb8a60e249268e9be1926fadc5c7b9d0be32",
}


def _check_panel(task):
    for name, digest in PINS.items():
        p = task / name
        assert not p.is_symlink(), name
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, name
    rule = task / "tests/review/selection_rule.md"
    rule_hash = hashlib.sha256(rule.read_bytes()).hexdigest()
    cfg = json.loads((task / "tests/grader_config.json").read_text())

    import math
    from collections import Counter

    panel = json.loads((task / "tests/hidden/episodes.json").read_text())
    data = json.loads((task / "tests/hidden/episode_selection.json").read_text())
    draws = json.loads((task / "tests/hidden/candidates.json").read_text())
    test = json.loads((task / "tests/hidden/rehearsal.json").read_text())
    assert data["rule_sha256"] == draws["rule_sha256"] == test["rule_sha256"] == rule_hash
    assert data["reference_commit"] == panel["reference_commit"]
    assert len(draws["candidates"]) == 168 and len(test["candidates"]) == 48
    assert len({c["seed"] for c in draws["candidates"] + test["candidates"]}) == 216
    assert len({c["scenario"] for c in draws["candidates"]}) == 24
    records = data["candidate_log"]
    selected = data["indices"]
    assert len(records) == data["candidates"] == 168
    assert len(selected) == len(set(selected)) == len(panel["episodes"]) == 48
    for i, row in enumerate(records):
        assert row["index"] == i and row["selected"] == (i in selected)
        assert all(row[k] == v for k, v in draws["candidates"][i].items())
        a = row["run1"]
        assert a == row["run2"]
        trace = a["progress_trace"]
        quota = math.floor(trace[26] * 1000) / 1000 if len(trace) >= 27 else 0.0
        assert quota == row["quota"]
        assert row["eligible"] == (not a["contact"] and not a["breach"] and quota >= 0.3 and a["progress"] >= quota)
    assert sum(r["eligible"] for r in records) == data["eligible"]
    assert panel["takt_period"] == 1350 and panel["episode_periods"] == 1500
    assert Counter(ep["mode"] for ep in panel["episodes"]) == {"nominal": 24, "empty": 8, "stress": 16}
    assert max(Counter(ep["scenario"] for ep in panel["episodes"]).values()) <= 4
    for ep, i in zip(panel["episodes"], selected):
        r = records[i]
        assert r["eligible"] and all(ep[k] == r[k] for k in ("scenario", "mode", "seed", "quota"))
    for k in ("unseen_clutter_free", "curtain_pruning"):
        checks = [records[i]["shortcuts"][k] for i in selected]
        assert sum(bool(x["contact"] or x["breach"]) for x in checks) == data["coverage"][k] >= 4


def test_fixed_evaluation_set():
    _check_panel(TASK)
