"""Check selection, frozen sources and the graded order using only the archived record."""
from pathlib import Path
from hashlib import blake2b, sha256
import json

TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm" / "hotpot_serving"


PINS = {
    "tests/review/panel.py": "266291bf350cb82e95bc9e4666f1af4939ee8e389ecd1f1d1eacc6aadfdddb17",
    "tests/verify.py": "d27e5eb6dba16d223ff90ad401fa3e276b469a99f444d232a3bb2f18630f1725",
    "tests/grader_config.json": "a84d477f8b3fc1092d37de7fab2a1bdbe76cad9401d9090ed9991b34615bf710",
    "solution/solve.sh": "6dd07186577834e59cdeeb057b77ffaf36e8c6c7d715f6024dd9f391162e5794",
    "tests/review/select_set.py": "1afbbecc99951308dcb387b01627326ffc0d7cb320e2951d34e86183a2c2f2c6",
    "tests/hidden/episodes.json": "b96f1c1f751a8bbccd8d1a2d9581e71419a37b958b8305b7c425b00676adadb4",
    "tests/hidden/episode_selection.json": "1340d138e9bce0fb718fcb3f048bb2aef6614d527819c8eff9e1d76431f08125",
    "tests/hidden/units_selection.json": "6262c2241bac6883129019d5b77d71fa7a30b41c3cb7678509b32f6b9a08e1ee",
    "tests/units.json": "54b5d9b8954c064074933770bcbb2794b2556bebd50e7bc6a71eed6554ff4481",
}


def check_archive(task):
    for name, digest in PINS.items():
        assert sha256((task / name).read_bytes()).hexdigest() == digest
    hidden = task / "tests" / "hidden"
    record = json.loads((hidden / "episode_selection.json").read_text())
    episodes = json.loads((hidden / "episodes.json").read_text())["episodes"]
    units = json.loads((task / "tests" / "units.json").read_text())["units"]
    assert len(units) == 6 and len(episodes) == 12
    assert len(record["frozen"]) == 13
    for name, digest in record["frozen"].items():
        assert name.startswith(("tests/", "solution/")) and ".." not in Path(name).parts
        assert sha256((task / name).read_bytes()).hexdigest() == digest
    for name in ("episode.py", "soup_env.py", "soup_sim.py"):
        expected = (task / "tests" / name).read_bytes()
        for directory in ("solution/oracle", "environment/setup/payload"):
            assert (task / directory / name).read_bytes() == expected
    draw = record["draws"][-1]
    assert draw["status"] == "made"
    key = bytes.fromhex(draw["key"])
    assert len(key) == 32

    def keyed(message):
        return int.from_bytes(blake2b(message.encode(), key=key, digest_size=8).digest(), "little")

    pool = [keyed(f"candidate|{uid}|{i}") for uid in sorted(units) for i in range(80)]
    assert pool == draw["pool_by_unit_then_index"] and len(set(pool)) == 480
    unit_record = json.loads((hidden / "units_selection.json").read_text())
    unit_key = bytes.fromhex(unit_record["key"])
    for i, uid in enumerate(sorted(units)):
        raw = blake2b(f"unit|{i}".encode(), key=unit_key, digest_size=8).digest()
        assert int.from_bytes(raw, "little") == unit_record["seeds"][uid]
    candidates = [c for c in record["candidates"] if c["draw"] == draw["draw"]]
    assert {c["unit"] for c in candidates} == set(units)
    assert len({c["seed"] for c in candidates}) == len(candidates)
    chosen = []
    for uid in sorted(units):
        batch = sorted((c for c in candidates if c["unit"] == uid), key=lambda c: c["index"])
        assert 4 <= len(batch) <= 80 and len(batch) % 4 == 0
        winners = []
        for i, candidate in enumerate(batch):
            assert candidate["index"] == i
            assert candidate["seed"] == keyed(f"candidate|{uid}|{i}")
            scores = [r["credit"] for r in candidate["wire"]]
            assert 1 <= len(scores) <= 3 and all(s == 1.0 for s in scores[:-1])
            if scores[-1] == 1.0:
                assert len(scores) == 3 and candidate["status"] == "kept"
                assert all(w["reason"] == "ok" and not w["sim_fault"] for w in candidate["wire"])
                winners.append(candidate)
            else:
                assert 0.0 <= scores[-1] < 1.0 and candidate["status"] == "rejected"
        assert len(winners) >= 2 and winners[1]["index"] >= len(batch) - 4
        chosen.extend(winners[:2])
    coverage = [sum(i in c["drawn"]["listed_places"] for c in chosen) for i in range(3)]
    assert coverage == draw["listed_by_place"] and min(coverage) >= 4
    for i in range(11, 0, -1):
        j = keyed(f"order|{i}") % (i + 1)
        chosen[i], chosen[j] = chosen[j], chosen[i]
    assert [f"{c['unit']}#{c['index']}" for c in chosen] == draw["graded_order"]
    assert [(c["unit"], c["seed"]) for c in chosen] == [(e["unit"], e["seed"]) for e in episodes]


def test_hotpot_serving_hidden_set():
    check_archive(TASK)
