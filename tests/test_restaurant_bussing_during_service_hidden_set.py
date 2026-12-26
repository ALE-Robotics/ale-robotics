"""Keep the fixed shifts and grading inputs tied to their reviewed versions."""

import hashlib
import json
import math
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "humanoid" / "restaurant_bussing_during_service"
PINS = {
    "environment/Dockerfile": "ec7a3acc0bfca945d0ce36d9c2f23592087b87b2aaf2403deac831ea7dd37a84",
    "tests/anchor.json": "be3a045ca871a7a1ecc37b568635de5a0e547562c9c2ff7a58a058ec4ab7572e",
    "tests/bistro_cell/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "tests/bistro_cell/cell.py": "1bdabd4662018b0327504e33019738f483611e6ce6fabe1b6a27d6d1f8440c20",
    "tests/bistro_cell/cleaning.py": "5c0437a569ea4655bc61838cebb7e1dfb5ea42764f326f559b53114f49953d6c",
    "tests/bistro_cell/control.py": "5c9046ada48dc935538340de1eaceab078ae941de25a1bf6fd2b12aa3ffd0572",
    "tests/bistro_cell/ibl.py": "3ba446576b320b31c960a068196f57b28f426f3e9fc390f4905a82eaa6a2e573",
    "tests/bistro_cell/layout.py": "b3de313e822d1cc035fc0e34f72783b570bc0e92af4380ad7f79f27cd4d7964d",
    "tests/bistro_cell/meshes.py": "e4d3c4d94e94ee6033e38355292536671483d448f720fb74ea20d6fe5362c00f",
    "tests/bistro_cell/natural_ik.py": "6a415148ab65936088ae941e54dbca152c43e175fbd35c0d51767dd1d587317b",
    "tests/bistro_cell/objects.py": "8f71af868fef74800c6fa5244b4c52cf958a0789e655c2ea2cea77d07d9ea6f0",
    "tests/bistro_cell/physics.py": "98ae43c91af2cba45e03ccf51abe856cf3747440a71803d23e5cdc9c1c1a2f8d",
    "tests/bistro_cell/props.py": "e6a79f6566c265965ca2f404086e93f20be699d4037c55be81a3d613a015904f",
    "tests/bistro_cell/reference.py": "afd7aceea8e9114282a30f3a08a7fa9360c8b450a40487b636d7819aa4d90330",
    "tests/bistro_cell/render.py": "08b77f78d3cf6227917ba355de7478e91762b77007beba1135fe1fbf9f0959ee",
    "tests/bistro_cell/robot.py": "223b284fd0ce69c6ed3f6b0d7f2348d67e0bcf150acdd70e567c8e6e0e7198e8",
    "tests/bistro_cell/room.py": "09aef0153edd740bfbe19b0232f1b74e52e1c096d78dbb20523ab23d5568d1e1",
    "tests/bistro_cell/scene.py": "a0fc4910feec83fee6e70d6d523218acc18d3ea7d943f19205cd3a0946fa56a0",
    "tests/bistro_cell/scoring.py": "843abf9a6aa3023ab910959b08684d2056f22bc0cbed540566d346976c576812",
    "tests/bistro_cell/server.py": "bde60a8f1e9191d3e5e84ebe8ed2ca37c6f4a69ddc2d35c0194677317c0547e3",
    "tests/bistro_cell/service.py": "7bf5a227b5a65387398f36a8becdb70ae91511ee6c9ec72ee1466a8ef3bb7ab6",
    "tests/bistro_cell/textures.py": "bec0e80c8ee1b1cc21b15457e36fd57116a75b6c77084e84b28955c73669c1d4",
    "tests/bistro_cell/walk_core.py": "dbac8d1a656f5d93bc0354d8748091aab64b7167ed4d85d08b6f4968d5c1f729",
    "tests/cellkit/__init__.py": "3e20c2c941da386c833d00867d61d7c50b0921eb6475542a78e485504aa9638a",
    "tests/cellkit/lockdown.py": "a713a867eaac37b9136cb2a4c6167720f6240ee92c780fc57fb0fe2f484c62e7",
    "tests/cellkit/netaudit.py": "e7ab773f22a95ad9a02100fa419293a0a75086f96d7f188dc240c9eb47922916",
    "tests/cellkit/nonet_exec.py": "10990cf4b6b0fa14394e9bf77be44c5212ec430cef34931884c69bb80d7495b6",
    "tests/cellkit/runner.py": "8d0018c511af0d70b8e69861ca8a13857cda2a1a3d788a8ff936354903a7cc5f",
    "tests/cellkit/verify_freeze.py": "9ff33af6c611623831c82766549cbd2b92409b224f0eb3dd4e7ec16c37de5ca5",
    "tests/cellkit/wire.py": "bfb0b2b907a1cab100cec3ac6c258de2a80cf1af9d31c9a800dcb25a05203e7b",
    "tests/given_hashes.json": "ed8bdf7e43777be10bbeb2ffe47cd8800a793d97ab87f6f7cb8cedf33c8302c2",
    "tests/grader_config.json": "8f2483888ef0a5d4387f07c7c15870b7dc4cfba6dd9075f6ed7bc93560b557d1",
    "tests/hidden/anchor_v1.json": "da53322f3b1530c4a798a783b95f20aec6dee30ef8b03274e1e650509670f84e",
    "tests/hidden/seeds.json": "ce86a5fc9d2e3842ac0a4f26bd61d783b04a6b2982cf387969c369d1442b16b3",
    "tests/hidden/seeds_v1.json": "4eb522b40fece72a4158fb036e67c36bad337cc9a47c14bbc3cbc22635b7444b",
    "tests/hidden/v2_official_1.json": "1905923cb1b2714ed329769e21ee1df3587a8a066b3ce852a269961a1df8f3bb",
    "tests/hidden/v2_official_2.json": "7e40b9c1100c93f25a6c80b33efaf28f90ae16e76531bfec6a489f31278b27da",
    "tests/hidden/v2_official_incomplete.json": "a7afa014f22ac2024048a976213f893bf61ccb5d2356897e5675a359a1c175a7",
    "tests/hidden/v2_rehearsal_1.json": "29e29ee7acfba00b72c539945655818217e32c4f67d127b1a394d23e2b3d6ddc",
    "tests/hidden/v2_rehearsal_2.json": "584d4cb1aa52e57320888434e9cacea4edebcbee74cd676151f0fa47ab4cda19",
    "tests/hidden/v2_rehearsal_receipt.json": "40c495b8c79f33ff9f5be803898383a8c78fc66a2a9e58a49ed0133881a37468",
    "tests/hidden/v3_official_1.json": "8644f8d208308ca64a82f76f4b1a1024af29e40087c2af35231a9d2284ba58a8",
    "tests/hidden/v3_official_2.json": "cbcb81f0e68f862e2dee8c4ed4b2bed67ae35c49680811bf70d11ebbea5552c8",
    "tests/hidden/v3_official_receipt.json": "b8cf9c987c5d18a94b57290bde67074397a57633031cace4f12bef23ea36e7b7",
    "tests/hidden/v3_rehearsal_1.json": "e1def9aa3c2cf7d5d3cf8f77df08ceec2da1122e270d7918077bd54af9686d90",
    "tests/hidden/v3_rehearsal_2.json": "f713e594d0dbd4bb9c2e52d8c2dc0cac22ecdcd77a83afb31d2d9752065cdead",
    "tests/hidden/v3_rehearsal_receipt.json": "3c81d4a426552307a2a0c78548ea49f10ed51c739cdab4b33dc5eae27bf842c9",
    "tests/numerics.json": "530ae8b1d9f94724566a1f5ddafbf3aa38722dce6f4742eedd8397d66be39ebe",
    "tests/numerics_check.py": "460c99b073d8d243f49761ac29a2d28f56ffdbb532e66a46a2761bdf1c9665a6",
    "tests/review/hidden_set.md": "f9c39ab413d5b2445dc3b70b510cfd1b612f0bcfe2f664d47c8e84182ce2c41a",
    "tests/review/panel_v2.md": "1b584caabbebf34c52df22f20f3a0d3d8a286175bfe876d84a114e0b3270b6b7",
    "tests/review/panel_v2_history.md": "982418ed067b8cf0ad2fbea53c789fcc29400fbb8ad9cd21e4e399d32e6c82d1",
    "tests/review/panel_v3.md": "3f45405b71164696800794d41c928c72dc62251ca4411da31ab131dda4c77f80",
    "tests/robotics_grader/__init__.py": "045b1692d8e9df2c11fc2d1dd9136d389b9dff03ce1c357195302b79dfca5e85",
    "tests/robotics_grader/account.py": "7951366893446c36a01e2dfc4549eaf3c6eb59dbb3e4c4f6c9cf93ff386f4d8c",
    "tests/robotics_grader/deadline.py": "144155712c967799eb9f5be53074498efc88ac99bb140327c9961735c56989cc",
    "tests/robotics_grader/probe.py": "3b02abe3184b1f36acd3b9135057221d19e79f90e2ea038ceee4ac9aa82df653",
    "tests/robotics_grader/scoring.py": "a5b6687ec98cdd63f01c0d5f8e3bb5f65ff9652996f4365d374394ec58b68d79",
    "tests/robotics_grader/seeds.py": "b795f63404d14f0c90ca0098582e80afabd251396b1f4d6ababf4e7f6037b5e1",
    "tests/robotics_grader/selftest.py": "3da2a8b8d758ac524978658cf34f0d70ce68ee0365726def05818dc36415f06b",
    "tests/robotics_grader/solver.py": "b3bc05b464d6e10fdce3e4eadb523c4b5c613f2323e1d42e8e7f7177473acff1",
    "tests/robotics_grader/stage.py": "67c9baa638fd34fbdb668cd43047718dfaaa7e9fd3c442c308f3347790922336",
    "tests/setup_payload/given/lib/bistro_client/__init__.py": "f747eba157996dd8fc7dfdb68cbdfd88998e4a33c855e4bfb936523ecb2bddb1",
    "tests/setup_payload/given/lib/bistro_client/client.py": "d74e039e7f6b08c015418001b92f0a9798000568ee1b23f5a392cd4edb91c6c4",
    "tests/test.sh": "0aafc0d5a85fee0a5ee9abd106f6a155a17a400ff74f60f69a201cdb1b3ad218",
    "tests/verify.py": "8c1b31a828cf207a2c62e261778ae7a01a1e81541346fe61c7380a25b68cab61"
}


# Requalification on the retained panel; archived independently as validate-1b8feb86.
PAN_HOOK_REQUALIFICATION = '''{
  "task": "restaurant_bussing_during_service",
  "change": "Use the signed pan-body lip axis for hook capture.",
  "historical": {
    "commit": "e3b55872f7ffb2bcf8373872446186ddd87fa3a2",
    "physics_sha256": "98ae43c91af2cba45e03ccf51abe856cf3747440a71803d23e5cdc9c1c1a2f8d",
    "official_receipt_sha256": "b8cf9c987c5d18a94b57290bde67074397a57633031cace4f12bef23ea36e7b7",
    "reference_mean": 0.5342043596062157
  },
  "successor": {
    "commit": "e47ba785e7877892ce911acaaf5ae62a5b0a71f0",
    "task_tree": "019dafd3578c2efd3d5746b29fb5827f96ed54a4",
    "physics_sha256": "0695d07b0176f30e71ffc98499146b6f6f7ec3c90cc2e9d4dd5328f75cea93de",
    "native_run": "validate-1b8feb86",
    "native_verification_sha256": "26e3f6d2887ce60908adc0c3666bd8804c6e3eeda474d64a3a00f371fc7dd274",
    "engine_commit": "43abab5015d6ff9ac67635d590f7e2d2dd68d73c",
    "validated_utc": "2026-12-22T10:24:38Z",
    "reference_mean": 0.5342043596062157
  },
  "retained_panel": {
    "size": 3,
    "same_order": true,
    "same_scores_per_shift": true,
    "positive_finite_scores": 3,
    "completed_reference_calls": 3,
    "normal_finishes": 3,
    "safe_closes": 3,
    "positive_table_components": 3,
    "all_five_ordinary_cameras": 3,
    "internal_errors": 0,
    "illegal_calls": 0,
    "score_errors": 0
  },
  "camera_checks": {
    "usable_rgb_depth_pairs_original": 15,
    "usable_rgb_depth_pairs_successor": 15,
    "total_per_revision": 15,
    "matches_historical_rgb_range_and_depth_coverage_per_revision": [
      13,
      13
    ],
    "identical_pixel_digest_between_revisions": false
  }
}
'''


def _check_panel(task):
    # PINS describes the historical selection and its reference implementation.
    # One subsequent physics correction was qualified on the same three shifts.
    assert hashlib.sha256(PAN_HOOK_REQUALIFICATION.encode()).hexdigest() == "9cb212073e8733d49f88d153bc8750d71187258669f250ae89fce5f88e181ef5"
    repair = json.loads(PAN_HOOK_REQUALIFICATION)
    physics = "tests/bistro_cell/physics.py"
    assert repair["historical"]["physics_sha256"] == PINS[physics]
    assert repair["historical"]["official_receipt_sha256"] == PINS["tests/hidden/v3_official_receipt.json"]
    # The safety clarification changes only the manual entry in the historical manifest.
    manifest = "tests/given_hashes.json"
    manual = "given/cell/cell_manual.md"
    current = "0ae45f88fcb6bcdbd61e1c5df382274d69e0a82290558ca346b3b491f7d82461"
    previous = "bfaa2f32ffbd2f9fd88121903d487d5c03f6e691c26ef3a669e2d80b74b0f4f9"
    raw = (task / manifest).read_bytes()
    assert json.loads(raw)[manual] == current and raw.count(current.encode()) == 1
    historical = raw.replace(current.encode(), previous.encode())
    assert hashlib.sha256(historical).hexdigest() == PINS[manifest]
    for folder in ("environment/setup/payload", "tests/setup_payload"):
        path = task / folder / manual
        assert not path.is_symlink() and hashlib.sha256(path.read_bytes()).hexdigest() == current
    active_pins = {**PINS, physics: repair["successor"]["physics_sha256"],
                   manifest: "0e450da1f0dbb93af5316881680e8a858bab1decf5323684d8c7d96375055613"}
    for name, expected in active_pins.items():
        path = task / name
        assert not path.is_symlink(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name

    data = json.loads((task / "tests/hidden/seeds.json").read_bytes())
    options = json.loads((task / "tests/grader_config.json").read_bytes())
    seeds = data["seeds"]
    assert all(type(seed) is int and seed >= 0 for seed in seeds)
    assert len(seeds) == len(set(seeds)) == options["episodes"] == 3

    hidden = task / "tests/hidden"
    prior = set(json.loads((hidden / "seeds_v1.json").read_bytes())["seeds"])
    for name in sorted(hidden.glob("v2_*_[0-9].json")):
        prior.update(json.loads(name.read_bytes())["seeds"])
    geometries = set()
    for stage in ("rehearsal", "official"):
        receipt = json.loads((hidden / f"v3_{stage}_receipt.json").read_bytes())
        assert receipt["stage"] == stage
        assert receipt["rule_sha256"] == PINS["tests/review/panel_v3.md"]
        blocks = {}
        for number, row in enumerate(receipt["blocks"], 1):
            name = f"v3_{stage}_{number}.json"
            assert row["name"] == name
            assert row["sha256"] == PINS[f"tests/hidden/{name}"]
            draw = json.loads((hidden / name).read_bytes())
            assert draw["rule_sha256"] == receipt["rule_sha256"]
            assert draw["historical_sha256"] == PINS["tests/hidden/seeds_v1.json"]
            assert draw["stage"] == stage and draw["block"] == number
            assert prior.issubset(set(draw["excluded"]))
            values = draw["seeds"]
            assert all(type(v) is int and 2**32 <= v < 2**63 for v in values)
            assert len(values) == len(set(values))
            assert not set(values).intersection(draw["excluded"])
            prior.update(values)
            blocks[number] = values
        retained = {}
        for row in receipt["rows"]:
            if not row["duplicate"]:
                assert row["geometry"] not in geometries
                geometries.add(row["geometry"])
            if row["kept"]:
                assert row["admit"] and row["safe"] and row["controller"]
                retained[row["block"], row["index"]] = row["score"]
        selected = [tuple(pair) for pair in receipt["selected"]]
        assert len(selected) == len(retained) == 3 and set(selected) == set(retained)
        assert receipt["mean"] == math.fsum(retained[pair] for pair in selected) / len(selected)
        if stage == "official":
            assert seeds == [blocks[b][i - 1] for b, i in selected]
            anchor = json.loads((task / "tests/anchor.json").read_bytes())
            assert anchor["value"] == receipt["mean"]
            assert repair["successor"]["reference_mean"] == receipt["mean"]
            assert repair["retained_panel"]["same_order"] and repair["retained_panel"]["same_scores_per_shift"]

    files = json.loads((task / "tests/given_hashes.json").read_bytes())
    for name, expected in files.items():
        if name.startswith("given/cell/survey/"):
            path = task / "environment/survey" / name.removeprefix("given/cell/survey/")
            assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name


def test_fixed_evaluation_set():
    _check_panel(TASK)
