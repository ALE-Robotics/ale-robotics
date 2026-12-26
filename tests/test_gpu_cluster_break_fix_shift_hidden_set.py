"""Keep the fixed shifts and grading inputs tied to their reviewed versions."""

import hashlib
import json
import math
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "humanoid" / "gpu_cluster_break_fix_shift"
PINS = {
    "environment/Dockerfile": "b7fcf36ab1180bfb443c7eac3fea8e6eba453214f8a1e75848c18da929367bd1",
    "tests/anchor.json": "a42ccc71c525470d4cf4faecac96f2957201844c6d108a7f8b048b74db206a95",
    "tests/cellkit/__init__.py": "f7ed390f0fc39eff342bd5fa551ed6c47ad955b2901db1693185167bc7673c82",
    "tests/cellkit/lockdown.py": "a713a867eaac37b9136cb2a4c6167720f6240ee92c780fc57fb0fe2f484c62e7",
    "tests/cellkit/netaudit.py": "e7ab773f22a95ad9a02100fa419293a0a75086f96d7f188dc240c9eb47922916",
    "tests/cellkit/nonet_exec.py": "10990cf4b6b0fa14394e9bf77be44c5212ec430cef34931884c69bb80d7495b6",
    "tests/cellkit/runner.py": "083d6248daf0b45f2d9f81bb3b5af0518f9f40a6e2d0c248d3cb2b1090769cb5",
    "tests/cellkit/verify_freeze.py": "9ff33af6c611623831c82766549cbd2b92409b224f0eb3dd4e7ec16c37de5ca5",
    "tests/cellkit/wire.py": "bfb0b2b907a1cab100cec3ac6c258de2a80cf1af9d31c9a800dcb25a05203e7b",
    "tests/dc_cell/__init__.py": "2955e36a2591919b58e803579e4e5eab0929eeb194378828f1bb860711f9abff",
    "tests/dc_cell/cell.py": "e9fd88a590ef2b5bb706bcd19eb07e5a49b41ab02321e9497f2ab38fc1d9af17",
    "tests/dc_cell/cluster.py": "8c3b26b4a0c47b3e7f5beb8ce21fc0d0965016571a008b218eb6dc6d5579d158",
    "tests/dc_cell/control.py": "c5041581eb235f9fbb93a70695e011136479d93bd7a9b4a1457e8617a72d0537",
    "tests/dc_cell/equipment.py": "eb1159201f8a0ede736bb7597bf4c9955eac4596f38c24bddd23eaca6f67c761",
    "tests/dc_cell/grips.py": "42c2a3649e5d125d68be40645ac21916aac9af9c5cf169eceaf74267e3251573",
    "tests/dc_cell/hall.py": "481e69d0dac48f1a3b3d5506e1ff3a62234102519ea2f353aebc407f777e8f08",
    "tests/dc_cell/ibl.py": "3b34a59cf3177644958fda39cc1d9a0ebe307714dbf605491ad54fcc75888664",
    "tests/dc_cell/look.py": "c713c5fab44451825566124534344e0edad72ad19ee72d0d2a4360abfc319d1f",
    "tests/dc_cell/mech.py": "fc266e6086fc73fe3ea9b95e1bf98e7eded0cb46390994bff8c93e7f48c5ef73",
    "tests/dc_cell/meshes.py": "fb7972a8794fa9782ca8c57e8271666dfd4cff53d51e8b0cd7a6f20ca5cf7d30",
    "tests/dc_cell/nav.py": "afb51466dd4d48c34615d8f7872b2058880a88bc39aee898a16da12b86d76bda",
    "tests/dc_cell/parts.py": "bd6dfcda2391f3badca9bb33d4a3f05edcbeaf250d532bcdf5c91ca711f86980",
    "tests/dc_cell/reference.py": "8fe5194e80ebc6ab28e357f4b00fb857482a8514bf6a4107ed10161d8cc0062a",
    "tests/dc_cell/refgpu.py": "172f2f29650bd3fa025677b057a84445d787944ea9a640967667b8c78f5e56db",
    "tests/dc_cell/refnode.py": "b2bad5de7c8bf3103458e870e7339c10897de7c96b17e326a22b3c79bfe7c379",
    "tests/dc_cell/refparts.py": "02db9788f92b4664c9d511b889a597784753e3455bf24a7e9f202367d71d73ac",
    "tests/dc_cell/refrear.py": "44bdf77e2a8dcdd622ed06189800eafab85297f532877c74ee552269886299a1",
    "tests/dc_cell/refskills.py": "6713dd4a33fc85fc20fe09d87f912b6eb4111e4e076958e59042227403a34e3e",
    "tests/dc_cell/robot.py": "cdf7cdc1fd0678cb02619981a9ec84736b0eda0c248bafe0dd95b37584133d1f",
    "tests/dc_cell/scene.py": "d9e417a9daf77c0781b2a8c9519ee0eae8560d6e23e8425848e6a4336fd836ad",
    "tests/dc_cell/scoring.py": "3b887ca0005bc680308b1a7419f27c64bf706fd2315f4b1d0b163a7c005d4eba",
    "tests/dc_cell/server.py": "f27fcc2238dac85e476b337f97779e55e5ef4e259a81a62bdcd9ff903757ee2f",
    "tests/dc_cell/textures.py": "763cbe9b2522893c8cbb0a2650b8f6c603ec1b37188b74272a36ea8c56de021e",
    "tests/dc_cell/walk_core.py": "dbac8d1a656f5d93bc0354d8748091aab64b7167ed4d85d08b6f4968d5c1f729",
    "tests/given_hashes.json": "bc592d9e6331bf98314278331790d6076f691e6b1eb1012005d0e98b753f7806",
    "tests/grader_config.json": "5083a279f3a8f7167c32a9077bbdc0740cecf80a0b85f253ec45fe954547c899",
    "tests/hidden/anchor_v1.json": "0628fd1a41dc2296a4dfc59fa76d25ac0ffe5cd4c1047da8322d0d20cfcf1e4a",
    "tests/hidden/seeds.json": "a970d681eed5c5cc81cbe758445e138c498da6733c0f1fbd7f74dd3e8d13677c",
    "tests/hidden/seeds_v1.json": "4818f5a442db5c6beb95e86c7c182c55dd23944b45fc384231aebd10af500d49",
    "tests/hidden/v2_official_1.json": "66ab26706f3908ac979b2927429cc1a3cdaa9cedc14ac3c4ab5cfe174d9981c1",
    "tests/hidden/v2_official_receipt.json": "2751fe7b6237ca2fa894424c300d7fefd981acfd0873091b3448585d6658bea8",
    "tests/hidden/v2_rehearsal_1.json": "ea2bb516328808da1a70f11c1516173ab2f289f8245a94b7dc0a229ab6e24dad",
    "tests/hidden/v2_rehearsal_receipt.json": "8bf7a3890b412b3d6a198725b95d9da9a1da87c84b1103a663d6110888f56e2b",
    "tests/numerics.json": "530ae8b1d9f94724566a1f5ddafbf3aa38722dce6f4742eedd8397d66be39ebe",
    "tests/numerics_check.py": "460c99b073d8d243f49761ac29a2d28f56ffdbb532e66a46a2761bdf1c9665a6",
    "tests/review/hidden_set.md": "3334d7f2465ce7b5ce38ea0c87f6e92afab3b0e6c1c2c65d6031bb2ecf3e85e9",
    "tests/review/panel_v2.md": "86726ab8ba39b89af04456804054c29a3f2760c8ae6b34e65614adff1a433269",
    "tests/robotics_grader/__init__.py": "045b1692d8e9df2c11fc2d1dd9136d389b9dff03ce1c357195302b79dfca5e85",
    "tests/robotics_grader/account.py": "7951366893446c36a01e2dfc4549eaf3c6eb59dbb3e4c4f6c9cf93ff386f4d8c",
    "tests/robotics_grader/deadline.py": "144155712c967799eb9f5be53074498efc88ac99bb140327c9961735c56989cc",
    "tests/robotics_grader/probe.py": "3b02abe3184b1f36acd3b9135057221d19e79f90e2ea038ceee4ac9aa82df653",
    "tests/robotics_grader/scoring.py": "a5b6687ec98cdd63f01c0d5f8e3bb5f65ff9652996f4365d374394ec58b68d79",
    "tests/robotics_grader/seeds.py": "b795f63404d14f0c90ca0098582e80afabd251396b1f4d6ababf4e7f6037b5e1",
    "tests/robotics_grader/selftest.py": "3da2a8b8d758ac524978658cf34f0d70ce68ee0365726def05818dc36415f06b",
    "tests/robotics_grader/solver.py": "b3bc05b464d6e10fdce3e4eadb523c4b5c613f2323e1d42e8e7f7177473acff1",
    "tests/robotics_grader/stage.py": "67c9baa638fd34fbdb668cd43047718dfaaa7e9fd3c442c308f3347790922336",
    "tests/setup_payload/given/lib/dc_client/__init__.py": "ead7c2fab5d582ecea33968b16c12b4aaf3040d92d2efeabf41218406f2bcbcf",
    "tests/setup_payload/given/lib/dc_client/client.py": "5ffcf4178d0c8c915bc27628419bcde51a80ee5d9828b07e46c70ec9625f0769",
    "tests/test.sh": "ba0ca92f0e8fc4f97e344f1baff931388e716e2f3833a4d59b346a7f81a514fc",
    "tests/verify.py": "4facc3d83c824516f2a97d83d2aadcd79d1c53581bb187f145ba304560869642"
}


SERVICE_ACCESS_REQUALIFICATION = r'''{
  "original_commit": "d789eded728abb17086566115f7e563cd519db47",
  "tested_commit": "052ee078bea1648d68984175a934e5b4cc02553e",
  "image": "sha256:a6a9c2dc849c6d9e2f1e1a3cffbf6e2b4c7983930d06ac9406ff6b42d86f3a5d",
  "registration_sha256": "54afc3aa7dce1e82e528a600db6c788e8657f664728fd4d365d817ff91db2aa3",
  "development_sha256": "ebc61993b743e3751743d54fb9cd40d6950e1615e71bd04e5c13759c4c074e8d",
  "clearance_sha256": "c0f08cda666f53e35fca22a2b24cb448bef962b9c5ebf201c6a0f3f3c39db164",
  "historical_inputs": {
    "tests/dc_cell/equipment.py": "eb1159201f8a0ede736bb7597bf4c9955eac4596f38c24bddd23eaca6f67c761",
    "tests/dc_cell/refrear.py": "44bdf77e2a8dcdd622ed06189800eafab85297f532877c74ee552269886299a1",
    "tests/given_hashes.json": "bc592d9e6331bf98314278331790d6076f691e6b1eb1012005d0e98b753f7806"
  },
  "qualified_inputs": {
    "tests/dc_cell/equipment.py": "e3ed3ef1e86e2a666cdf00234be56bf950edd1940dfe643ee192d18306c44ad4",
    "tests/dc_cell/refrear.py": "f3ce9d38758e9c584358dea4776249a201ce681f98aad99baa2d8b9502e76d92",
    "tests/given_hashes.json": "6da950fb724738826ad67396a9479cb07e33811a56a4577be681ee8e1ce87bed"
  },
  "panels": {
    "rehearsal": {
      "historical_receipt_sha256": "8bf7a3890b412b3d6a198725b95d9da9a1da87c84b1103a663d6110888f56e2b",
      "frozen_sha256": "0e1456fd02b47efa22362f9d5e229621acd370a5a7044c275c1a59c9d7c811a3",
      "native_logs_sha256": "2453042974fdc11c6be09cc9c2f17e3a8c5c838a0ccd09b348a734c051f6ee4e",
      "frozen_utc": "2026-12-22T13:14:59.773463+00:00",
      "admitted": [2, 3, 10, 12, 13, 15, 16],
      "scores": [0.925, 0.95, 0.95, 0.0, 0.925, 0.925, 0.925, 0.925, 0.925, 1.0, 0.61, 1.0, 1.0, 0.925, 1.0, 1.0],
      "mean": 0.9666666666666667
    },
    "official": {
      "historical_receipt_sha256": "2751fe7b6237ca2fa894424c300d7fefd981acfd0873091b3448585d6658bea8",
      "frozen_sha256": "ee501b3b0e54af2fb8a0abf23d15fa086ad243dd31100efb89da5f74e0bc0259",
      "native_logs_sha256": "6a2c3c8e49edd665f03de94d1bcc19fe9e5ad01563e56aa9a891e9ecfb668c06",
      "frozen_utc": "2026-12-22T14:21:52.768404+00:00",
      "admitted": [3, 6, 7, 8, 14, 15],
      "scores": [0.925, 0.0, 1.0, 0.885, 0.635, 1.0, 0.95, 1.0, 0.56, 0.925, 0.925, 0.925, 0.925, 0.95, 1.0, 0.925],
      "mean": 0.9833333333333334
    }
  }
}
'''


HISTORICAL_REFERENCE_RECORD = r'''{
 "metric": "shift_score",
 "direction": "higher",
 "value": 1.0,
 "full_at": 0.98,
 "source": "Measured by the privileged reference in validate-166e5c2b on 0e394e3e427c6ca256a7904eef0ca2c9ecec0b9c, using the three fixed shifts in tests/hidden/seeds.json. The full verification reproduced the mean in tests/hidden/v2_official_receipt.json.",
 "note": "shift_score is already on [0, 1]: the shift mean of the cell's stage score (the shift's points less the incident charges, over 10), a shift with a safety violation scoring 0. The reward is the measured score. The review threshold uses the measured reference and full_at. The reference repeats to four decimal places. The review line is 1.0 × 0.98 = 0.98. The reward is the unscaled measurement."
}
'''
CURRENT_REFERENCE_SHA256 = "7b34ff13670c1b555189533bbb7a01c8a7985ef6df68c2639e4a9bf400790858"


def _check_panel(task):
    # The first pins and frozen receipts describe the historical selection.
    # The successor rechecked the same 32 cases, using three updated inputs.
    assert hashlib.sha256(SERVICE_ACCESS_REQUALIFICATION.encode()).hexdigest() == "16d14cd5c3dcbc9a54955f977d8173e159f2b3708280fe2600e02b8ffaaffdc4"
    successor = json.loads(SERVICE_ACCESS_REQUALIFICATION)
    old_inputs = successor["historical_inputs"]
    new_inputs = successor["qualified_inputs"]
    assert set(old_inputs) == set(new_inputs) == {
        "tests/dc_cell/equipment.py", "tests/dc_cell/refrear.py", "tests/given_hashes.json"
    }
    assert all(PINS[name] == expected for name, expected in old_inputs.items())
    anchor_path = "tests/anchor.json"
    assert hashlib.sha256(HISTORICAL_REFERENCE_RECORD.encode()).hexdigest() == PINS[anchor_path]
    for name, expected in {**PINS, **new_inputs, anchor_path: CURRENT_REFERENCE_SHA256}.items():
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
    geometries = set()
    for stage in ("rehearsal", "official"):
        receipt = json.loads((hidden / f"v2_{stage}_receipt.json").read_bytes())
        assert receipt["stage"] == stage
        assert receipt["rule_sha256"] == PINS["tests/review/panel_v2.md"]
        blocks = {}
        for number, row in enumerate(receipt["blocks"], 1):
            name = f"v2_{stage}_{number}.json"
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
        assert receipt["mean"] == sum(retained[pair] for pair in selected) / len(selected)
        qualified = successor["panels"][stage]
        assert qualified["historical_receipt_sha256"] == PINS[f"tests/hidden/v2_{stage}_receipt.json"]
        assert qualified["admitted"] == [r["index"] for r in receipt["rows"] if r["admit"]]
        scores = qualified["scores"]
        assert len(scores) == len(receipt["rows"]) == 16
        assert all(0.0 <= score <= 1.0 for score in scores)
        assert qualified["mean"] == sum(scores[i - 1] for _, i in selected) / len(selected)
        if stage == "official":
            assert qualified["frozen_utc"] > successor["panels"]["rehearsal"]["frozen_utc"]
            anchor = json.loads((task / "tests/anchor.json").read_bytes())
            previous = json.loads(HISTORICAL_REFERENCE_RECORD)
            assert previous["value"] == receipt["mean"]
            assert abs(anchor["value"] - qualified["mean"]) <= math.ulp(anchor["value"])
            assert anchor["value"] * anchor["full_at"] == previous["value"] * previous["full_at"]
            assert seeds == [blocks[b][i - 1] for b, i in selected]

    files = json.loads((task / "tests/given_hashes.json").read_bytes())
    for name, expected in files.items():
        if name.startswith("given/cell/survey/"):
            path = task / "environment/survey" / name.removeprefix("given/cell/survey/")
            assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name


def test_fixed_evaluation_set():
    _check_panel(TASK)
