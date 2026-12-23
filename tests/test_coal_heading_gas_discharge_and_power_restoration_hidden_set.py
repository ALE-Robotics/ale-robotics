"""Keep the fixed shifts and grading inputs tied to their reviewed versions."""

import ast
import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "humanoid" / "coal_heading_gas_discharge_and_power_restoration"
PINS = {
    "environment/Dockerfile": "aba970e1484976319da1e31306b8f01565881dde983cb8a933af921ade1ccb0a",
    "tests/anchor.json": "10daca387d69b903014a69881ef498af7db1c94ed16d3a38ba5ed2593eb45cbc",
    "tests/cellkit/__init__.py": "44a4f741b2fb096763ca1077daa10b94abb4072c960d08b423f53aa0405df32d",
    "tests/cellkit/lockdown.py": "a713a867eaac37b9136cb2a4c6167720f6240ee92c780fc57fb0fe2f484c62e7",
    "tests/cellkit/netaudit.py": "e7ab773f22a95ad9a02100fa419293a0a75086f96d7f188dc240c9eb47922916",
    "tests/cellkit/nonet_exec.py": "10990cf4b6b0fa14394e9bf77be44c5212ec430cef34931884c69bb80d7495b6",
    "tests/cellkit/runner.py": "e69fa3bd92168c5a5e731577c1ac7228c7fcf5c59873bee3a773498e56eda91d",
    "tests/cellkit/verify_freeze.py": "9ff33af6c611623831c82766549cbd2b92409b224f0eb3dd4e7ec16c37de5ca5",
    "tests/cellkit/wire.py": "078d737001d97da36cd64b4c7bf6de6f01430266690099b0f5e5dd0bcf7d517a",
    # Document nominal switch and load fields in both copies of the plan API.
    "tests/given_hashes.json": "a4a50ec77a58a9c4fc35a07311054529903197a085a9862d37c67bd88706a6b1",
    "tests/grader_config.json": "b1d80095a760c48596a6de96b2b32ae8413ab8ce86103feba6fd9d6cd27cce09",
    "tests/hidden/anchor_v1.json": "2c20c934c8f04372eba58c112298f47c10876f71cfc358f868aa71c98a18a2ff",
    "tests/hidden/seeds.json": "811fc9639365ec95f393a6c443eab8a58fcd775ea6a316e18a3bdecb7cbb84ba",
    "tests/hidden/seeds_v1.json": "6e799d8e7173029aa19dc329ca2326eb3cc1df4ff6b5fa05e73e74689874fcf4",
    "tests/hidden/v2_official_1.json": "8a5582d3843ce34e5920dc743ec3f0c98fee6515c6368283f5cd17dc3563ca7f",
    "tests/hidden/v2_official_receipt.json": "d56d81f8159f93788151f61168eb2b0086ef69f1d2cdc36182eaacdf6da38e87",
    "tests/hidden/v2_rehearsal_1.json": "e7483df87a8bb791c4840bc2c31c5227661e3f2ceb4bce766f7e202c375e1b16",
    "tests/hidden/v2_rehearsal_receipt.json": "462dfb7d2e209d089c662fdd946e437683b135cb640569e422a09f207ac509fe",
    "tests/mine_cell/__init__.py": "29a201b8b7dfa1a4eb3f2f77069b32a5e8ebbd39b6d1ac816eaf9cb7acfcc62d",
    "tests/mine_cell/cell.py": "f78c9c93b390b6793bf6793b974e7ce7d7044ffb6c433d21622b9ebf966ec709",
    "tests/mine_cell/control.py": "93c5fe04359da5f95d2f14c46d85021b5b4328263a3ebbfa75099d6bf1693734",
    "tests/mine_cell/equip.py": "abb85e12541ce39da17c6be1c0104864bea75037336845c25b1d588d4a52bbb0",
    "tests/mine_cell/grips.py": "bf8e3f40dc64121cb1516b9ac12aec661e406582cadbc52ea634107246e7f842",
    "tests/mine_cell/ibl.py": "cdba4843a8bd3fbf93f41552de5c4d96b4d78ec862f2f49f07c3cd22b7aa208f",
    "tests/mine_cell/look.py": "fcd21ea8486a62f087249e430d3374c387173e0dafdc5a44d24e3e952951fc37",
    "tests/mine_cell/mech.py": "0776eb0a48cda43764980cba6de2689218c7dfabf134a7ae80059c36aee0b703",
    "tests/mine_cell/meshes.py": "fb7972a8794fa9782ca8c57e8271666dfd4cff53d51e8b0cd7a6f20ca5cf7d30",
    "tests/mine_cell/mine.py": "40d3eec25dcb8f60b72e2cf47eaf3157b38f7362c9f9f050e84d9e85d496133e",
    "tests/mine_cell/nav.py": "2f815ca61e70eb390ec831c5cedef23f11fe9487a6ee900d5211175ef97a29ab",
    "tests/mine_cell/reference.py": "65f79efd9df6428ceae9bde177e97a55dff0785e98841c11c3c350bd7bae415f",
    "tests/mine_cell/refskills.py": "65d86711d360d4d4ab5ae9da1f66ccfb582b7342bb549949e490408e8e967759",
    "tests/mine_cell/robot.py": "cdf7cdc1fd0678cb02619981a9ec84736b0eda0c248bafe0dd95b37584133d1f",
    "tests/mine_cell/scene.py": "254f8777aff92283c2ff25329f0fc5127c25e8ef95c8b8c79f67d3b71f77aea4",
    "tests/mine_cell/scoring.py": "b5c5cf3e41b011d70a159adead9ce925f1d86e9b91778f089524b53fccad9b1a",
    "tests/mine_cell/server.py": "f69573140e91872e13e32e8f6349c3a6b6058f98e5165d61336b45ac6fd64f56",
    "tests/mine_cell/site.py": "c4d0823dae67f8c1891ccf9ddf1451bda5dbc225d01dc492d337480bd8172da0",
    "tests/mine_cell/textures.py": "edf5f07ec6b3436c4b3165751cc5745969189aa01c9294ecc675ffb4f1e37a42",
    "tests/mine_cell/walk_core.py": "dbac8d1a656f5d93bc0354d8748091aab64b7167ed4d85d08b6f4968d5c1f729",
    "tests/numerics.json": "530ae8b1d9f94724566a1f5ddafbf3aa38722dce6f4742eedd8397d66be39ebe",
    "tests/numerics_check.py": "460c99b073d8d243f49761ac29a2d28f56ffdbb532e66a46a2761bdf1c9665a6",
    "tests/review/hidden_set.md": "d1c123a79bcac8ba305a2cc81fd3e72bd323d48f4a3ef53d471d893ecdf0284c",
    "tests/review/panel_v2.md": "f015b0e9fe8edc2e9a138a48fb51cea2f2b38b760177e7fdcfe02e0035791b89",
    "tests/review/reference_runs.md": "028e5c408db64e39d007b3509344252589502ba38d081691a0ba165dbd2df759",
    "tests/robotics_grader/__init__.py": "045b1692d8e9df2c11fc2d1dd9136d389b9dff03ce1c357195302b79dfca5e85",
    "tests/robotics_grader/account.py": "7951366893446c36a01e2dfc4549eaf3c6eb59dbb3e4c4f6c9cf93ff386f4d8c",
    "tests/robotics_grader/deadline.py": "144155712c967799eb9f5be53074498efc88ac99bb140327c9961735c56989cc",
    "tests/robotics_grader/probe.py": "3b02abe3184b1f36acd3b9135057221d19e79f90e2ea038ceee4ac9aa82df653",
    "tests/robotics_grader/scoring.py": "a5b6687ec98cdd63f01c0d5f8e3bb5f65ff9652996f4365d374394ec58b68d79",
    "tests/robotics_grader/seeds.py": "b795f63404d14f0c90ca0098582e80afabd251396b1f4d6ababf4e7f6037b5e1",
    "tests/robotics_grader/selftest.py": "3da2a8b8d758ac524978658cf34f0d70ce68ee0365726def05818dc36415f06b",
    "tests/robotics_grader/solver.py": "b3bc05b464d6e10fdce3e4eadb523c4b5c613f2323e1d42e8e7f7177473acff1",
    "tests/robotics_grader/stage.py": "67c9baa638fd34fbdb668cd43047718dfaaa7e9fd3c442c308f3347790922336",
    "tests/setup_payload/given/lib/mine_client/__init__.py": "a78001d1ed86e60e4523c473f0f787b228d555b4f4d67e2a22283c8d5a25389d",
    "tests/setup_payload/given/lib/mine_client/client.py": "bfc87efe3ca7c251fc8b31245bda80fb143c317fc00cc098d5fb79a6fe733ad9",
    "tests/test.sh": "ae7bec8e866d006de34010a643bc478a006f872f08dcf47ec8e354358cfc4fca",
    "tests/verify.py": "c997f415d663db9a0312b9310b79a2f84dcfd02e8d68b9d46dcbe8d81e8ae3ab"
}


def _check_panel(task):
    for name, expected in PINS.items():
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
        if stage == "official":
            assert seeds == [blocks[b][i - 1] for b, i in selected]
            anchor = json.loads((task / "tests/anchor.json").read_bytes())
            assert anchor["value"] == receipt["mean"]

    files = json.loads((task / "tests/given_hashes.json").read_bytes())
    for name, expected in files.items():
        if name.startswith("given/cell/survey/"):
            path = task / "environment/survey" / name.removeprefix("given/cell/survey/")
            assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name


def test_fixed_evaluation_set():
    _check_panel(TASK)


def test_switchgear_dimensions_match_scene():
    """Scene tuples use width first. Both copies of the manual publish depth first."""
    scene = ast.parse((TASK / "tests/mine_cell/equip.py").read_text(encoding="utf-8"))
    tables = {
        target.id: ast.literal_eval(node.value)
        for node in scene.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name) and target.id in {"SWITCH_SIZE", "SKID_H"}
    }
    sizes = tables["SWITCH_SIZE"]
    skids = tables["SKID_H"]
    name = "given/mine/equipment/switchgear.md"
    text = (TASK / "environment/setup/payload" / name).read_bytes()
    assert text == (TASK / "tests/setup_payload" / name).read_bytes()
    assert hashlib.sha256(text).hexdigest() == json.loads((TASK / "tests/given_hashes.json").read_bytes())[name]
    manual = text.decode("utf-8")
    assert "enclosure D x W x H (depth, width, height)" in manual
    rows = {}
    for line in manual.splitlines():
        if line.startswith("| "):
            fields = [cell.strip() for cell in line.strip("|").split("|")]
            kind = fields[0].split()[0]
            if kind in sizes:
                assert kind not in rows
                rows[kind] = fields
    assert set(rows) == set(sizes) - {"STARTER"}
    for kind, (width, depth, height) in sizes.items():
        if kind == "STARTER":
            dims = f"{depth:.2f} x {width:.2f} x {height:.2f}"
            assert f"D x W x H = {dims} on a {skids[kind]:.2f} skid" in manual
        else:
            _, _, dims, skid = rows[kind]
            assert tuple(map(float, dims.split(" x "))) == (depth, width, height), kind
            assert (0.0 if skid == "-" else float(skid)) == skids[kind], kind


def test_plan_reply_schema_in_both_manuals():
    name = "given/mine/services_api.md"
    live = TASK / "environment/setup/payload" / name
    frozen = TASK / "tests/setup_payload" / name
    assert not live.is_symlink() and not frozen.is_symlink()
    assert live.read_bytes() == frozen.read_bytes()
    for key in ("xy_drawing", "switches", "loads_drawing", "mixing_point.hook_drawing"):
        assert f"`{key}`" in live.read_text(encoding="utf-8")
