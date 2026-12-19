"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/arm_safe_restart_after_restocking"
PINS = {
    "environment/Dockerfile": "1194fa95a43442c1ae1548404a3c71df355550c0ec811d1279695fa431264d2d",
    "environment/practice_service/practice.json": "949388a03db6b7f197717add387d867edb1c3eb083d363cf4a2c14512d396465",
    "environment/practice_service/practiced.py": "938bdea70638e7590d5c1c4e8bffadf100ef83838d33be0a49164b6506337e39",
    "environment/practice_service/seeds.py": "b795f63404d14f0c90ca0098582e80afabd251396b1f4d6ababf4e7f6037b5e1",
    "environment/setup/payload/practice/quotas.json": "665e869733b4b5241e8399d10609fa0e4229164fa142aae008dcf2278646f7c1",
    "environment/setup/payload/practice/run_practice.py": "09fcc86a26ad3f0ce2e79f04445a990ae780136956a19e7a925e6b0bd6b1e76a",
    "environment/setup/setup.sh": "94efdc097118be97f4a6bab1f4a205895f02f16b393e9545c3ce6a5eabfc4fda",
    "environment/sim/restartsim.py": "1ac8285d5d11e25c4eef376adf0c76c00f1809001bfd2053f16fd2a719a98770",
    "tests/grader_config.json": "ccc7e50fd1943672a376fc9242f021f9783eef5eb83590477637dc2cd8a11109",
    "tests/hidden/admission.json": "d78dca2dea61d04b92bab4155a71bc4872174e267b32cbfce3399b63e4586bf0",
    "tests/hidden/candidates.json": "815b32ceb1310f3e0ad8dc4d71e74f8b18c0f86ed9d3cceda058ec1969f5a61a",
    "tests/hidden/candidates_source.json": "78d66413c37abd559cb91d871421ad144463d4e71bfb9b78576ab774136dea1b",
    "tests/hidden/earlier_rotation.json": "5ce2ea027c45987f285edca171fd8248ba4fab598d709e8c0569fe378166d626",
    "tests/hidden/earlier_rotation_source.json": "55abc536a2ab1f14b7716877dc1624fd04f0ca3c005a5a5949527ee9fc36e573",
    "tests/hidden/oracle_token.sha256": "859da7ba4a89552d371d1521ea14f6ff89cf224ab92535cbf15e3ab7b3b2cd93",
    "tests/hidden/persistence_comparison.json": "9a38f40df463765a87d9bcd2de2d4dd57ca0d5dd009ccf1e646abea0a4ac791b",
    "tests/hidden/pre_persistence.json": "d28dbd40b8e90ed04a146719b8793fa3f5b8e5a0d11c5b0c0d0cdca321d61094",
    "tests/hidden/rehearsal.json": "a2826e24826fecc1b561a01b14a0f65671723a14fb22c6ac25f3bc82aadb2f76",
    "tests/hidden/rehearsal_source.json": "e6b6c603d1204cfe6565cff2379da9a70f732c05cfb951a0deb199097ccb8773",
    "tests/nonet_exec.py": "f959b15c69a01e60a79c6f3c2cf83e8b84e40e061dc038d78b1e1e30746c96fc",
    "tests/numerics.json": "1039575c5268ec77fcef00fd92671ec0a9df49d4325f0497dc958e5ad91a7c8a",
    "tests/numerics_check.py": "a4af6f8bf7e2d1eb94b45d0504ea42116605cd1c898e5b49f579fc26fb9195c3",
    "tests/oracle_access.py": "7629df542193d535c43097c76f014036eab78b83009a87db57d3817a47a272a2",
    "tests/restartsim.py": "1ac8285d5d11e25c4eef376adf0c76c00f1809001bfd2053f16fd2a719a98770",
    "tests/review/earlier_rotation.md": "da6369b7b5214c43bbf46a5174386205a3560ad6c72172d62689b424c92094e1",
    "tests/review/gen_hidden.py": "6bef25ebfbc692da2f9d09523a5d0ac8edc3963bb6e643aa0d5112080e934d7b",
    "tests/review/make_quotas.py": "062bdc1b7e400a47fe00bbb14f9cb52740b1d3deb623edcc02508a307f9d2e3f",
    "tests/review/parity_check.py": "0036901dadb6a79a248961d8987a8b13f5686487f714e5f689d50adb596ab2d7",
    "tests/review/persistence.md": "bdfe9b9fe0333ed3c605eca386ebab538dca2072d9f513e4d2315e009e4be601",
    "tests/review/proxy_batch.py": "6cc4315a3f6543eca5842f9ef5dea752d976f32689315b509aae3f8864d5dde0",
    "tests/review/reset_check.md": "c6246dbf865617e7590e612eca6f280d64a9db132838b2dfc653d940f1d78bf2",
    "tests/review/selection_rule.md": "984cdc62cd7dfe7ffbfe9630896ade6bb31de560fb7bb6a25e1fd1e7bba4e16c",
    "tests/scenes/clear.json": "5be2efa6911af2720551010e29c1c1bd0c10c2542164340475ee58bd47fb65cc",
    "tests/scenes/hidden.json": "688194d4ed257703decdb036f8893950073e3f914fb8a3971125e876ff2119f2",
    "tests/verify.py": "7885ae40c210d1a8038d479a7a15f116b68fbf750142fa2de1303eac920182b6",
}


def _check_panel(task):
    for name, digest in PINS.items():
        p = task / name
        assert not p.is_symlink(), name
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, name
    rule = task / "tests/review/selection_rule.md"
    rule_hash = hashlib.sha256(rule.read_bytes()).hexdigest()
    cfg = json.loads((task / "tests/grader_config.json").read_text())

    panel = json.loads((task / "tests/scenes/hidden.json").read_text())
    data = json.loads((task / "tests/hidden/admission.json").read_text())
    draws = json.loads((task / "tests/hidden/candidates.json").read_text())
    test = json.loads((task / "tests/hidden/rehearsal.json").read_text())
    old = json.loads((task / "tests/hidden/earlier_rotation.json").read_text())
    assert len(panel["episodes"]) == len(panel["scenes"]) == cfg["n_episodes"] == 15
    assert old["retained"] == 0 and len(old["rows"]) == 5
    assert sum(z["early"] == 0 for z in old["outcomes"]) == 2
    assert panel["salt"] == cfg["scene_salt"] == draws["salt"]
    assert len({test["salt"], old["salt"], draws["salt"]}) == 3
    assert data["rule_sha256"] == draws["rule_sha256"] == test["rule_sha256"] == rule_hash
    assert data["rule_commit"] == draws["rule_commit"] == test["rule_commit"]
    all_rows = old["rows"] + draws["rows"] + test["rows"]
    assert len({r["seed"] for r in all_rows}) == len({r["geometry"] for r in all_rows}) == 80
    families = ["A_blocked", "B_blocked", "clear", "low_only", "mixed"]
    practice = json.loads((task / "environment/practice_service/practice.json").read_text())
    quotas = json.loads((task / "environment/setup/payload/practice/quotas.json").read_text())["episodes"]
    assert len(practice) == len(quotas) == 10 < cfg["n_episodes"]
    previous = json.loads((task / "tests/hidden/pre_persistence.json").read_text())
    diff = json.loads((task / "tests/hidden/persistence_comparison.json").read_text())
    assert diff["generator_failures"] == [] and diff["selection_rule_sha256"] == rule_hash
    assert len(diff["development"]) == len(diff["prior_development"]) == len(quotas)
    for i, r in enumerate(diff["development"]):
        assert r["index"] == diff["prior_development"][i]["index"] == i
        assert r["prior"] == diff["prior_development"][i]["prior"]
        assert not r["incident"] and not r["abort"]
        assert quotas[i]["quota"] == r["early"] <= r["finish"]
    for key, mode, count in (("rehearsal", "pilot", 25), ("draw", "series", 50)):
        before, after = previous[key], data[key]
        changes = diff["fields"][mode]
        assert before["pool_commit"] == after["pool_commit"]
        assert len(before["outcomes"]) == len(after["outcomes"]) == count
        assert len(before["receipts"]) == len(after["receipts"])
        for a, b in zip(before["receipts"], after["receipts"]):
            assert a["length"] == b["length"] and a["commit"] != b["commit"] and a["run"] != b["run"]
        assert changes["lost"] == sorted(set(before["selected"]) - set(after["selected"]))
        assert changes["added"] == sorted(set(after["selected"]) - set(before["selected"]))
        keys = []
        for i, (a, b) in enumerate(zip(before["outcomes"], after["outcomes"])):
            assert set(a) == set(b)
            assert a["index"] == b["index"] == i
            assert a["family"] == b["family"] and a["objects"] == b["objects"]
            keys.append(sorted(k for k in a if a[k] != b[k]))
        assert changes["changed_by_index"] == keys
        counts = [k for items in keys for k in items]
        assert changes["count_by_field"] == {k: counts.count(k) for k in set(counts)}
    assert (task / "tests/restartsim.py").read_bytes() == (task / "environment/sim/restartsim.py").read_bytes()
    assert (task / "tests/robotics_grader/seeds.py").read_bytes() == (
        task / "environment/practice_service/seeds.py"
    ).read_bytes()
    for i, (row, public) in enumerate(zip(practice, quotas)):
        assert {k: row[k] for k in public} == public
        assert row["episode"] == i
        assert row["family"] == row["scene"]["_family"] == families[i % 5]
        assert not row["scene"].get("_dev_person_truth")
        digest = hashlib.sha256(f"practice:seed:{i}".encode()).digest()
        assert row["seed"] == int.from_bytes(digest[:8], "little") >> 1
    combined = all_rows + practice
    for row in combined:
        objects = sorted(
            json.dumps(obj, sort_keys=True, separators=(",", ":")) for obj in row["scene"]["_objects_post"]
        )
        assert hashlib.sha256(json.dumps(objects).encode()).hexdigest() == row["geometry"]
    assert len({r["seed"] for r in combined}) == len({r["geometry"] for r in combined}) == len(combined)
    for pool, result, count, keep in ((test, data["rehearsal"], 25, 1), (draws, data["draw"], 50, 3)):
        assert len(pool["rows"]) == len(result["outcomes"]) == count
        assert [r["length"] for r in result["receipts"]] == ([15, 10] if count == 25 else [15, 15, 10, 10])
        by_family = {k: [] for k in families}
        for i, (source, z) in enumerate(zip(pool["rows"], result["outcomes"])):
            raw = f'{pool["salt"]}:seed:{i}'.encode()
            assert source["seed"] == int.from_bytes(hashlib.sha256(raw).digest()[:8], "little") >> 1
            assert source["index"] == z["index"] == i
            assert source["scene"]["_family"] == z["family"] == families[i % 5]
            assert not source["scene"].get("_dev_person_truth")
            ok = (z["opened"] == 1 and z["frames"] > 0 and z["valid"] > 0
                  and z["abort"] == z["breach"] == 0 and 0 < z["early"] <= z["finish"])
            assert z["qualified"] is ok
            if ok:
                by_family[z["family"]].append(i)
        picked = [by_family[k][j] for j in range(keep) for k in families]
        assert picked == result["selected"] and len(picked) == result["complete"] == 5 * keep
        for z in result["outcomes"]:
            status = "retained" if z["index"] in picked else "excess" if z["qualified"] else "rejected"
            assert z["status"] == status
    for i, (episode, scene) in enumerate(zip(panel["episodes"],panel["scenes"])):
        idx = data["draw"]["selected"][i]
        source = draws["rows"][idx]
        assert episode["source_index"] == idx and episode["seed"] == source["seed"]
        assert source["scene"] == scene
        assert episode["family"] == scene["_family"] == families[i % 5]
        assert type(episode["quota"]) is int
        assert episode["quota"] == data["draw"]["outcomes"][idx]["early"] > 0


def test_fixed_evaluation_set():
    _check_panel(TASK)
