"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/accessory_drive_belt_installation_backside_idler"
PINS = {
    "tests/beltcell/__init__.py": "4091b73084d231298b2968695805e8f878913aba1f57b604e7da2f59e7715b21",
    "tests/beltcell/cameras.py": "087ea9a8916e3b7338420d9570119eff681a99230a48158cc3ddcefddd9b2bd5",
    "tests/beltcell/client.py": "f1c7e375b70dfb2602f78bfd9b5e0c4cbe7d24d784541b2232810d566f62596f",
    "tests/beltcell/control.py": "aeface229f93d2ab2c8bc54f3648258b09d84afc72c3dc55e5527fcd9c698238",
    "tests/beltcell/drive.py": "8e792ec4354b08bf2be4b8b943fb49808761cf4518d4bd02f52586ef41b01cf4",
    "tests/beltcell/episode.py": "5ac49603c83825737f595a53abf77b0bb15ece2a004c387181963be177b76631",
    "tests/beltcell/layout.py": "4c9724fb063d76f6aac625233e8785b91ac6f1beb503395ba3b98e60fdf7203a",
    "tests/beltcell/physics.py": "56c070d5d4f207f4b8dbca33eabb41573a784e380faac356ca9202ac2b30b833",
    "tests/beltcell/rules.py": "5e77fdc3214f10d4b03d410b25c47419855652813ecb57e410b924d51f1ebf7a",
    "tests/beltcell/server.py": "c1bc11fa9decb5f32106b011021db1c66c3129f53c953a8fd970e2d4c061f248",
    "tests/cellkit/__init__.py": "459abf805ebb7c8ced4f35f1454af153caf418557e88628a7bc99d45e0731a69",
    "tests/cellkit/lockdown.py": "a713a867eaac37b9136cb2a4c6167720f6240ee92c780fc57fb0fe2f484c62e7",
    "tests/cellkit/netaudit.py": "41edc0a803d65475afaa8257cc15961aff856daae973331d39e60f8743c4951c",
    "tests/cellkit/nonet.py": "4255307a5c95b2d60c1640f39a00ba182b5d303f17b693595eba0844ed8f426a",
    "tests/cellkit/runner.py": "574430392350ea9334b3ad20ee6ec3e46c9c280fd001413e45344a90138b50a2",
    "tests/cellkit/seeds.py": "ddf1cfe4a9dcba9761ee0e674209a076212c0532c783e8971f84556fb009ea4a",
    "tests/cellkit/verify_freeze.py": "9ff33af6c611623831c82766549cbd2b92409b224f0eb3dd4e7ec16c37de5ca5",
    "tests/cellkit/wire.py": "2855fdb3c8e91543b3d9cdf7f4615653eef1484a622ec5bdb65819b1d69432d2",
    "tests/given_hashes.json": "35c07f0f8c1bfe9be5297a5d70fa03e57e1489248245c22c339c17f67b0a4bd8",
    "tests/grader_config.json": "f1d6e7bfb4085758ddeb48d8e458946deb4c9516274c78254f89b33941bc9a60",
    "tests/hidden/admission.json": "e543c67e320a6496c01c4b1680580756cdae1d4820f751b15182ee0e14163ffd",
    "tests/hidden/candidates.json": "a1c0b034ab91e499770c24138afbb58e83579ec412ee75ce6c4e33082033171b",
    "tests/hidden/oracle_token.sha256": "6a277be023cbffc5952e51576ca4e500cccb48e515f0cec83f2d3c73b708485d",
    "tests/hidden/rehearsal.json": "6ad5a7472dfbe4aa4254af0eb6204370f4bdecafb6ea93a49df70a35c6e258fb",
    "tests/hidden/seeds.json": "4395c48cdc0c8844be47bd29be1ad0565a3f18016cc6f416c7c83ccc7c22720d",
    "tests/hidden/selection.json": "51d5686a474aae3b75a7fd35deb37c8b17c7cef9b201ca7f858b10d5e38e6e4b",
    "tests/numerics.json": "530ae8b1d9f94724566a1f5ddafbf3aa38722dce6f4742eedd8397d66be39ebe",
    "tests/numerics_check.py": "65b8d44c928e6fbd3a57de805b2f0c3f56b1bc78470082709fecdfc56053aa16",
    "tests/review/inspect_cohort.py": "f53e46929c16f519d4e6fe177d0e774fbcde77da2ebab7966a746df96a175811",
    "tests/review/observe.py": "fc5d56a46fff82055b1787dac20e2da38bbe7f8ae80fff944bde1785b92106b5",
    "tests/review/select_set.py": "0d071e9255a1f23c00e027f4233a89117b270d543f22815d2c64025b61298e34",
    "tests/review/selection_rule.md": "1e653b0e0c0dbbffca6ff2c9db3fc4ae740c5d8c34e6135a7be784b66caf592e",
    "tests/verify.py": "67bc03bd0173f6c6f80e26898080ea5d6871e66ebe9106e75536b7d6123e8394",
}


DUAL_PINS = {
    "tests/verify.py": "7e36a8f36cdba9053f704ce214d2593b67a3193a28196b136185a7d70ed4f39f",
    "tests/offline_verify.py": "68ef5a12aa574316e2651e4eb722b8551552521ef73027637847dfd0ae216fea",
    "tests/belt_session.py": "a32b37fa7afaff9d1ca9d3599f6d16c4194c46da06b58088c1cde3e89985fc95",
    "environment/setup/online/graded_service.py": "a041280fbc777aa17a7c8cff12894e205f190ea26374d19fc97bf938342cc013",
    "environment/setup/online/service.json": "0fe426394aedd96af1946e519459e3d03468914d0b7c146c19ea012b2ae814da",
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
