"""Verify both pool records, the admitted orders and their frozen inputs."""
import json
from hashlib import sha256
from pathlib import Path
import runpy

TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm/mixed_box_palletizing"
PINS = {
    "environment/Dockerfile": "40f1abd422d75ec37a2e75b34de49c3b08e8db7aad7f8a2e2d2e695d6a0a6f8a",
    "environment/setup/lab/lab.json": "86a3d93d20c7d10c62ae6815f18372a801e56db3453efddba5c7af7062208c23",
    "environment/setup/lab/practice.json": "28f6939bed3fde79419cbb5b1aa049ec1e81db8f0db0a9bde42b9d7cc2cb2f27",
    "environment/setup/lab/pallet_cell.py": "6d9ec828bd5f49b535a87aac2f8f4f4bcdce6e492fcfdaae2536ae41b2d9cb9f",
    "tests/pallet_cell.py": "6d9ec828bd5f49b535a87aac2f8f4f4bcdce6e492fcfdaae2536ae41b2d9cb9f",
    "tests/verify.py": "c61d1a97aed2a2ba4b074c305ebbc8e56d8f38faa3664d4ddc1d832928bff5ab",
    "tests/grader_config.json": "f4b70d407886d93ec99602e16873209e6aad16675f16cb2d2f8792682eec0a03",
    "tests/numerics_check.py": "460c99b073d8d243f49761ac29a2d28f56ffdbb532e66a46a2761bdf1c9665a6",
    "tests/numerics.json": "1d4351ff845109360bdb848b6f12068e096929c3eb3c29c677241a5049560d69",
    "solution/controller/controller.py": "0debd732f5f1b0137e4560faafc686bc01000cbb715689bf0722702961759f40",
    "solution/solve.sh": "c1d80420ec4a7ffead13766ac6238337d35580e92c585e3db33802573d812539",
    "tests/review/panel.py": "be313a7da7d11a5e0c5de4fd5c1b395de4645ba0a8a87352661f9084c6a92b9a",
    "tests/review/offline.py": "0362ecd6ccd7b62b5d2ed0de4e8bc880f21215a3b9bf9a989b2d11150ae9db21",
    "tests/review/retired_pool.json": "adbc6eb057aca7cb0eb3c7eeaccd7a3aba5abbc144793dbb863f4512806ba29a",
    "tests/review/retired_record.json": "f8711ed0644164751ad4e8a55783a5825c6f168ccc1b2fc32346c0c1a5cbcc69",
    "tests/review/sampling.md": "ff5dbd7d22317999d5691001096cf5277b118c62ddb334489d865a1ea137aeda",
    "tests/review/check_view.py": "11077134006155d472fcf697786d42a01a584289b8a64d7439e024bfebad3658",
    "tests/review/rehearsal.json": "eb4afdb0cb7df83b293fe05ede22158344315c4ed63232c82a4f3ff17639295d",
    "tests/review/scored.json": "70aa27c6ca5c7c940eab2b3318b077b06796f4ee424dd626ebe11354e0cdee7b",
    "tests/review/rehearsal_record.json": "f21d19ea03419a74d819771752e4eb83ba717bc1a3f5fbc4e8feb03917a0cf25",
    "tests/review/scored_record.json": "0f417c6b1855cfde6d53dd2f47c343c79cdb54dee884d9a55c05e918efb98697",
    "tests/hidden/catalog.json": "cdfd497f0bdeeb8b0eb75f721300afb6a1402b087cd17632e9b780113f088dab",
    "tests/hidden/episodes.json": "2db406c53b72a70ea2be9ec6138960a03d16f7cbccdc221a97fba29874f8e004",
    "tests/hidden/oracle_token.sha256": "786519e5053ac48556988ea8c723c054eb8d431f6cf3dd62186b28279479b8e4"
}


def check_panel(task):
    for name, expected in PINS.items():
        assert sha256((task / name).read_bytes()).hexdigest() == expected
    lab = task / "environment/setup/lab"
    review = task / "tests/review"
    hidden = task / "tests/hidden"
    assert (lab / "pallet_cell.py").read_bytes() == (task / "tests/pallet_cell.py").read_bytes()
    practice = json.loads((lab / "practice.json").read_bytes())
    api = runpy.run_path(str(review / "panel.py"))
    seen = {api["geometry"](order, practice["catalog"]) for order in practice["orders"].values()}
    retired = api["load"]("retired_pool")["rows"]
    assert len(retired) == 65 and sum(x["complete"] for x in api["load"]("retired_record")["results"]) == 4
    seen.update(r["geometry"] for r in retired)
    for i, phase in enumerate(("rehearsal", "scored")):
        pool = api["load"](phase)
        record = api["load"](phase + "_record")
        rows = api["generate"](phase, bytes.fromhex(pool["key"]), pool["rows"])
        assert rows == pool["rows"] and len({r["seed"] for r in rows}) == 65
        assert len({r["geometry"] for r in rows} - seen) == 65
        seen.update(r["geometry"] for r in rows)
        assert all((r["seed"] >> 60) == i + 6 for r in rows)
        assert record["rule_sha256"] == PINS["tests/review/sampling.md"]
        assert record["generator_sha256"] == PINS["tests/review/panel.py"]
        assert record["candidate_sha256"] == PINS["tests/review/" + phase + ".json"]
        nominated = api["select"](rows, record["results"])
        assert record["winners"] == [r["ordinal"] for r in nominated]
        assert record["full_panel"] == 1.0 and len(record["view"]) == 8
        for result in record["results"]:
            assert result["changed"] / result["pairs"] >= 0.1
            expected = "selected" if result["ordinal"] in record["winners"] else (
                "surplus" if result["complete"] else "incomplete")
            assert result["decision"] == expected
        for view in record["view"]:
            assert min(view["valid"]) > 0.9 and view["fid"][:3] == [12, 12, 12]
            assert view["labels"][0] == view["labels"][2] > 0
        fixed = api["episodes"](nominated)
        assert sha256((json.dumps(fixed, indent=1) + "\n").encode()).hexdigest() == record["episodes_sha256"]
        if phase == "scored":
            assert fixed == json.loads((hidden / "episodes.json").read_bytes())


def test_mixed_box_palletizing_hidden_set():
    check_panel(TASK)
