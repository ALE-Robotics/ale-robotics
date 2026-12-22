"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/accessory_drive_belt_installation"
PINS = {
    "tests/beltcell/__init__.py": "882f619aff4cbd4e85a8480e5d33b944d2e6f613a127202068d837ad62307fe9",
    "tests/beltcell/cameras.py": "087ea9a8916e3b7338420d9570119eff681a99230a48158cc3ddcefddd9b2bd5",
    "tests/beltcell/client.py": "f1c7e375b70dfb2602f78bfd9b5e0c4cbe7d24d784541b2232810d566f62596f",
    "tests/beltcell/control.py": "aeface229f93d2ab2c8bc54f3648258b09d84afc72c3dc55e5527fcd9c698238",
    "tests/beltcell/drive.py": "12951863ad803192b9d59ae923c9735bf899b5d3750dc7b1b4e113ade5ba3210",
    "tests/beltcell/episode.py": "e6fbdba64f82afb52ee5c9206b3a455e056bbbb9551ebb01f858382ddc9b1c46",
    "tests/beltcell/layout.py": "69f149231094371ba8c5f57aaef12047300862a5e88c581ed34790ef329cbc27",
    "tests/beltcell/physics.py": "19a2ec61bfd821d59885049e93939b2a88ef3d84d48e44c5450d6b83a5d57df5",
    "tests/beltcell/rules.py": "5e77fdc3214f10d4b03d410b25c47419855652813ecb57e410b924d51f1ebf7a",
    "tests/beltcell/server.py": "19843c2594fab0101ae9e3df8f0aa675cd22150d35d628123f374f3deb28c629",
    "tests/cellkit/__init__.py": "459abf805ebb7c8ced4f35f1454af153caf418557e88628a7bc99d45e0731a69",
    "tests/cellkit/lockdown.py": "a713a867eaac37b9136cb2a4c6167720f6240ee92c780fc57fb0fe2f484c62e7",
    "tests/cellkit/netaudit.py": "41edc0a803d65475afaa8257cc15961aff856daae973331d39e60f8743c4951c",
    "tests/cellkit/nonet.py": "4255307a5c95b2d60c1640f39a00ba182b5d303f17b693595eba0844ed8f426a",
    "tests/cellkit/runner.py": "574430392350ea9334b3ad20ee6ec3e46c9c280fd001413e45344a90138b50a2",
    "tests/cellkit/seeds.py": "ddf1cfe4a9dcba9761ee0e674209a076212c0532c783e8971f84556fb009ea4a",
    "tests/cellkit/verify_freeze.py": "9ff33af6c611623831c82766549cbd2b92409b224f0eb3dd4e7ec16c37de5ca5",
    "tests/cellkit/wire.py": "2855fdb3c8e91543b3d9cdf7f4615653eef1484a622ec5bdb65819b1d69432d2",
    "tests/given_hashes.json": "b621cb3a351a687320ab39108bdef351345c7ea3d65c2a56219592a4c1beb4c0",
    "tests/grader_config.json": "f1d6e7bfb4085758ddeb48d8e458946deb4c9516274c78254f89b33941bc9a60",
    "tests/hidden/admission.json": "bd7079fe7c3ba633046ea01e8d6815dc05639fb2f8c4a74104dec2f402c1f836",
    "tests/hidden/candidates.json": "e485317667c18ae23727c88d9e8b2591839484b51fe09f2dd3612768abe3a4ee",
    "tests/hidden/oracle_token.sha256": "695ed446c1e8967037abd64fc01738e0447e41567c624de0f48b70c5feb6f471",
    "tests/hidden/rehearsal.json": "ecca75f6303daaf0fc579eb987ae3a4e899330cbf6d4ec8fc4a65afad76ac48f",
    "tests/hidden/seeds.json": "01c3a2dcbb1c41a92873b6dcc38933ff284262229de334dcefc3050d7c6b78bd",
    "tests/hidden/selection.json": "e42bfbd2d73fca04e04fa12f4a6f7bcb7a6fdc8d41143d47215479411aaede8b",
    "tests/numerics.json": "530ae8b1d9f94724566a1f5ddafbf3aa38722dce6f4742eedd8397d66be39ebe",
    "tests/numerics_check.py": "65b8d44c928e6fbd3a57de805b2f0c3f56b1bc78470082709fecdfc56053aa16",
    "tests/review/inspect_cohort.py": "f53e46929c16f519d4e6fe177d0e774fbcde77da2ebab7966a746df96a175811",
    "tests/review/observe.py": "6412bacb6ba953fc249b2d3d068a616dca587e0526316747b2aacf76b406150b",
    "tests/review/select_set.py": "c59965931278d34394d3b34b0311de7a4f4dbaaf2e28776f15c7f20086fd0749",
    "tests/review/selection_rule.md": "1e653b0e0c0dbbffca6ff2c9db3fc4ae740c5d8c34e6135a7be784b66caf592e",
    "tests/verify.py": "ed5ab8c47d5461bf22696b97ff477c0e8c9e8f550fa1d1f2fab027aacfdc160d",
}


DUAL_PINS = {
    "tests/verify.py": "7e36a8f36cdba9053f704ce214d2593b67a3193a28196b136185a7d70ed4f39f",
    "tests/offline_verify.py": "8b3cd29d82659d8da3b09cb6e1d322678c133a0e0aae3bdc2ca9c71556c82eee",
    "tests/belt_session.py": "a32b37fa7afaff9d1ca9d3599f6d16c4194c46da06b58088c1cde3e89985fc95",
    "environment/setup/online/graded_service.py": "a041280fbc777aa17a7c8cff12894e205f190ea26374d19fc97bf938342cc013",
    "environment/setup/online/service.json": "d43d24863729bb8aca9e3e99498ba552941b3a7140962c4011bd5e9fd0abcaea",
    "environment/setup/setup.sh": "948a19686cffc50cddec6bd50d9c61a29a8791f3a5dcf3de1e1551fd11fc8fab"
}


def _check_panel(task):
    # Keep the historical reset admission intact. The moment correction
    # applies only to an active belt hold, never to an empty-hand reset.
    selection = json.loads((task / "tests/hidden/selection.json").read_text())
    assert selection["frozen"]["tests/beltcell/rules.py"] == "448bbfed779565557950b066d7f76336ac6a71e8604da50c3312333017728955"
    live = task / "environment/setup/online/cell/beltcell/rules.py"
    service = json.loads((task / "environment/setup/online/service.json").read_text())
    assert not live.is_symlink()
    assert hashlib.sha256(live.read_bytes()).hexdigest() == service["cell_sha256"]["rules.py"] == PINS["tests/beltcell/rules.py"]
    for name, digest in PINS.items():
        p = task / name
        assert not p.is_symlink(), name
        content = p.read_bytes()
        if name == "tests/verify.py" and (task / "tests/offline_verify.py").is_file():
            # Keep the offline admission hash. Undo only the two reviewed output hooks.
            for path, expected in DUAL_PINS.items():
                target = task / path
                assert not target.is_symlink() and hashlib.sha256(target.read_bytes()).hexdigest() == expected, path
            content = (task / "tests/offline_verify.py").read_bytes()
            content = content.replace(b'read_anchor(os.environ.get("ARB_OFFLINE_ANCHOR", "anchor.json"))', b'read_anchor()')
            content = content.replace(
                b'path=os.environ.get("ARB_OFFLINE_VERDICT") or os.path.join(STAGE_DIR, "verdict.local.json"), diagnostic=text',
                b'path=os.path.join(STAGE_DIR, "verdict.local.json")',
            )
        assert hashlib.sha256(content).hexdigest() == digest, name
    rule = task / "tests/review/selection_rule.md"
    rule_hash = hashlib.sha256(rule.read_bytes()).hexdigest()
    cfg = json.loads((task / "tests/grader_config.json").read_text())
    record = json.loads((task / "tests/hidden/admission.json").read_text())
    assert record["rule_sha256"] == rule_hash
    used = set()
    shapes = set()
    for name, source, count, quota in (("rehearsal", "rehearsal", 4, 3), ("draw", "candidates", 8, 6)):
        pool = json.loads((task / f"tests/hidden/{source}.json").read_text())
        assert pool["rule_sha256"] == rule_hash
        assert pool["rule_commit"] == record["rule_commit"]
        assert pool["inspector"] == PINS["tests/review/inspect_cohort.py"]
        rows = record[name]["runs"]
        assert len(rows) == count
        assert [r["index"] for r in rows] == list(range(count))
        assert [r["seed"] for r in rows] == pool["candidates"]
        for r in rows:
            assert r["seed"] not in used and r["geometry"] not in shapes
            used.add(r["seed"])
            shapes.add(r["geometry"])
        chosen = [r["index"] for r in rows if r["start_ok"]][:quota]
        assert len(chosen) == quota
        assert chosen == record[name]["kept"] == [r["index"] for r in rows if r["status"] == "retained"]
    release = json.loads((task / "tests/hidden/seeds.json").read_text())["seeds"]
    assert release == [rows[k]["seed"] for k in chosen]
    assert len(release) == cfg["episodes"] == record["n"] == 6


def test_fixed_evaluation_set():
    _check_panel(TASK)
