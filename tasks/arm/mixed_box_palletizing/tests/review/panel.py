"""Maintainer-only sampling and reference replay. Run in the task image, outside grading."""

import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

TESTS = Path(__file__).resolve().parents[1]
CATALOG = json.loads((TESTS / "hidden/catalog.json").read_text())
KINDS = sorted(CATALOG)
PHASES = ("rehearsal", "scored")


def geometry(order, catalog):
    return hashlib.sha256(json.dumps([catalog[k]["size"] for k in order]).encode()).hexdigest()


def volume(order):
    return sum(math.prod(round(x * 1000) for x in CATALOG[k]["size"]) for k in order)


def generate(phase, key, recorded=None, excluded=None):
    """Recreate the raw stream. Recorded rejection codes permit a lightweight audit."""
    if recorded is None:
        from offline import feasible

    assert len(KINDS) == 14 and len(key) == 32
    rows = []
    for i in range(65):

        def word(suffix):
            label = f"pallet-v2/{phase}/{i}/{suffix}".encode()
            return int.from_bytes(hashlib.blake2b(label, key=key, digest_size=8).digest(), "big")

        seed = ((6 + PHASES.index(phase)) << 60) + word("cell") % (1 << 60)
        j = 0
        drops = ""
        screened = i >= 5
        for attempt in range(1, 4097):
            order = []
            while len(order) < 16 + i % 5:
                u = word(f"kind/{j}")
                j += 1
                if u < (2**64 // 14) * 14:
                    order.append(KINDS[u % 14])
            v = volume(order)
            if not 480_000_000 <= v <= 630_000_000:
                drops += "V"
                continue
            if screened:
                if recorded is None:
                    rejected = not feasible(order, CATALOG)
                else:
                    rejected = attempt < recorded[i]["attempts"]
                if rejected:
                    if excluded is not None:
                        excluded.append((i, attempt, order))
                    drops += "G"
                    continue
            break
        else:
            raise RuntimeError("order quota unfilled")
        rows.append(
            dict(
                ordinal=i,
                seed=seed,
                order=order,
                attempts=attempt,
                screened=screened,
                drops=drops,
                volume_mm3=v,
                geometry=geometry(order, CATALOG),
            )
        )
    return rows


def load(name):
    return json.loads((TESTS / "review" / (name + ".json")).read_text())


def draw(phase):
    key = os.urandom(32)
    excluded = []
    rows = generate(phase, key, excluded=excluded)
    old = json.loads((TESTS / "hidden/episodes.json").read_text())
    old.extend(load("retired_pool")["rows"])
    if phase == "scored":
        old.extend(load("rehearsal")["rows"])
    practice = json.loads((TESTS.parent / "environment/setup/lab/practice.json").read_text())
    seen = {geometry(o, practice["catalog"]) for o in practice["orders"].values()}
    seen.update(geometry(o["order"], CATALOG) for o in old)
    seeds = {o["seed"] for o in old}
    assert len({r["seed"] for r in rows} - seeds) == 65
    assert len({r["geometry"] for r in rows} - seen) == 65
    assert rows == generate(phase, key, rows)
    counts = {kind: 0 for kind in KINDS}
    for _, _, order in excluded:
        for k in order:
            counts[k] += 1
    sizes = [volume(order) for _, _, order in excluded]
    distribution = dict(
        count=len(excluded), kinds=counts, total_volume_mm3=sum(sizes), largest_mm3=max(sizes, default=0)
    )
    print(
        json.dumps(dict(phase=phase, key=key.hex(), rows=rows, geometric_rejections=distribution), indent=1)
    )


def replay(phase, start):
    sys.path.insert(0, str(TESTS))
    os.environ["ALE_STAGE_DIR"] = str(TESTS)
    import verify as v

    cfg = v.stage_config()
    uid, gid = v._agent_ids()
    assert uid != 0 and os.geteuid() == 0 and v.egress_self_test(uid, gid)
    v.GuardedSolver.uid, v.GuardedSolver.gid, v.GuardedSolver.guard = uid, gid, True
    v.check_arithmetic(uid, gid)
    workdir = v.stage_submission(uid, gid)
    assert v.oracle_token_ok(workdir)
    pool = load(phase)
    assert pool["rows"] == generate(phase, bytes.fromhex(pool["key"]), pool["rows"])
    for row in pool["rows"][start:]:
        name = str(row["ordinal"])
        lock = v.ProbeLock(None, rate=cfg["probe_rate"], pass_fraction=cfg["probe_pass_fraction"])
        state = v.Run([name], lock, *v.read_anchor(), cfg, True, {}, time.monotonic())
        episode = dict(name=name, order=row["order"], seed=row["seed"])
        v.run(state, cfg, workdir, [episode], CATALOG)
        assert v.kill_agent_processes(uid)
        assert not state.grader_errors and not state.aborted and not state.budget_cuts
        assert lock.ok and lock.total > 0
        passed = bool(state.scores[name])
        reason = "" if passed else state.notes[name].partition("not shipped: ")[2] or "cause not identified"
        print(
            json.dumps(
                dict(
                    ordinal=row["ordinal"],
                    complete=passed,
                    cause=reason,
                    pairs=lock.total,
                    changed=lock.passed,
                )
            ),
            flush=True,
        )


def select(rows, results):
    assert len(results) == len(rows) == 65
    assert all(
        i == r["ordinal"] == rows[i]["ordinal"]
        and r["pairs"] >= r["changed"] > 0
        and r["complete"] == (not r["cause"])
        for i, r in enumerate(results)
    )
    passes = [row for row, r in zip(rows, results) if r["complete"]]
    assert len(passes) >= 8
    return sorted(passes, key=lambda r: (-r["volume_mm3"], r["ordinal"]))[:8]


def episodes(chosen):
    return [dict(name=f"e{i}", seed=row["seed"], order=row["order"]) for i, row in enumerate(chosen)]


if __name__ == "__main__":
    command, phase, *args = sys.argv[1:]
    assert phase in PHASES
    if command == "draw":
        draw(phase)
    elif command == "run":
        replay(phase, int(args[0]))
    elif command == "select":
        chosen = select(load(phase)["rows"], [json.loads(s) for s in sys.stdin])
        print(json.dumps(episodes(chosen), indent=1))
    else:
        raise ValueError(command)
