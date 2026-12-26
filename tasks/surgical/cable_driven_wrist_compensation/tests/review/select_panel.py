"""Maintainer only. Run each command in a separate process in the pinned image."""

import argparse
import hashlib
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review.panel_io import (  # noqa: E402
    ROOT,
    RULE,
    KINDS,
    check_config,
    encode,
    geometry,
    pack,
    require,
    sha,
    stage,
)


def now():
    return datetime.now(timezone.utc).isoformat()


def read(p):
    return json.loads(p.read_bytes())


def write(p, data):
    with p.open("xb") as stream:
        stream.write(encode(data) + b"\n")


def sources():
    paths = [
        "plant.py",
        "case.py",
        "trajectories.py",
        "endoscope.py",
        "render_frames.py",
        "grader_config.json",
        "test.sh",
        "review/__init__.py",
        "review/select_panel.py",
        "review/panel_io.py",
        "hidden/oracle_token.sha256",
    ]
    for name in ("instrument_model", "robotics_grader"):
        paths.extend(
            str(p.relative_to(ROOT))
            for p in (ROOT / name).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
        )
    result = {p: sha(ROOT / p) for p in sorted(paths)}
    # The optional verifier-only transport pin has its own integrity check.
    cfg = read(ROOT / "grader_config.json")
    if "hidden_gt" in cfg:
        cfg.pop("hidden_gt")
        result["grader_config.json"] = hashlib.sha256(
            (json.dumps(cfg, indent=2) + "\n").encode()
        ).hexdigest()
    return result


def inventory(root):
    task = ROOT.parent
    setup = task / "environment/setup"
    specs = read(setup / "render/specs.json")
    practice = setup / "payload/instruments"
    require(len(specs) == 3, "example count")
    files = sorted(
        f
        for f in (task / "solution").rglob("*")
        if f.is_file() and "__pycache__" not in f.parts
    )
    write(
        root / "inventory.json",
        dict(
            seeds=[4101, 4102, 4103, *range(8001, 8201)],
            geometry=[geometry(s) for s in specs.values()],
            motors=[
                sha(practice / name / "calibration/motors.csv")
                for name in sorted(specs)
            ],
            reference={str(f.relative_to(task)): sha(f) for f in files},
        ),
    )


def draw(folder, source, exclusions):
    folder.mkdir()
    seeds = [int.from_bytes(os.urandom(8), "big") for _ in range(8)]
    write(folder / "pool.json", dict(source=source, seeds=seeds, utc=now()))
    validate_seeds(seeds, exclusions)


def validate_seeds(seeds, exclusions):
    require(
        len(seeds) == len(set(seeds)) == 8
        and not set(seeds) & set(exclusions["seeds"])
        and all(type(s) is int and 0 <= s < 2**64 for s in seeds),
        "seed collision or count",
    )


class Trace:
    """Forward all NumPy calls without consuming an additional random number."""

    def __init__(self, stream):
        self.stream = stream
        self.kinds = set()

    def __getattr__(self, key):
        return getattr(self.stream, key)

    def choice(self, choices, *a, **kw):
        value = self.stream.choice(choices, *a, **kw)
        if isinstance(choices, list) and choices and choices[0] == "reach":
            self.kinds.add(str(value))
        return value


def build(folder, seeds, excluded, cfg, v):
    import numpy as np

    target = folder / "bundles"
    target.mkdir()
    rows = []
    for i, seed in enumerate(seeds):
        stream = Trace(np.random.default_rng(seed))
        case = v.C.make_case(
            stream,
            cfg["episodes_per_instrument"],
            cfg["episode_seconds"],
            cfg["friction_spread"],
            cfg["lag_spread"],
        )
        rec, inst = case["rec"], case["inst"]
        spec = rec["spec"]
        require(
            rec["motor_rows"].shape == (24000, 7)
            and np.isfinite(rec["motor_rows"]).all(),
            "incomplete motor log",
        )
        require(
            len(spec["stamps"]) == len(spec["angles"]) > 0
            and np.all(np.diff(spec["stamps"]) > 0),
            "invalid frame sequence",
        )
        with tempfile.TemporaryDirectory() as scratch:
            f = Path(scratch)
            v.C.write_case(str(f), case)
            motors = sha(f / "calibration/motors.csv")
            require(
                motors not in excluded["motors"]
                and geometry(spec) not in excluded["geometry"],
                "duplicate or excluded calibration",
            )
            excluded["motors"].append(motors)
            excluded["geometry"].append(geometry(spec))
            v.RF.render_spec(spec, str(f / "calibration/endoscope"))
            path = target / f"{i}.zip"
            pack(path, f, case)
        row = dict(
            index=i,
            sha256=sha(path),
            geometry=geometry(spec),
            motors=motors,
            kinds=sorted(stream.kinds),
            frames=len(spec["stamps"]),
            pose=spec["pos"],
            lag=inst.tau,
            friction=inst.mu,
            play=inst.pi_r,
            occlusion=spec["occluder"]["p"],
            motion_range=np.ptp(rec["motor_rows"][:, 4:], axis=0),
        )
        write(folder / f"build-{i}.json", row)
        rows.append(row)
    require(set().union(*(r["kinds"] for r in rows)) == KINDS, "missing motion family")
    return rows


def run(folder, rows, v, cfg):
    """Use the ordinary grade loop with stored material and capture its evidence."""
    require(
        os.geteuid() == 0 and os.environ.get("ALE_VERIFY_PYTHON"),
        "use a verifier sandbox",
    )
    (folder / "run").mkdir()
    out = folder / "run"
    start = time.monotonic()
    require(v.clear_agent_account()["cleared"], "uncleared agent account")
    sub = Path(v.agent_home()) / "submission"
    require(v.oracle_token_ok(str(sub)), "reference credential required")
    real_run, real_score, real_write = v.run_program, v.tip_sq_errors, v.write_verdict
    evidence = []

    def program(path, config):
        answer, reason = real_run(path, config)
        evidence.append(dict(reason=reason, episode_mse=[]))
        return answer, reason

    def score(*args):
        sq = real_score(*args)
        require(sq.shape == (7900,), "tip count")
        evidence[-1]["episode_mse"].append(float(sq.mean()))
        return sq

    def capture(verdict, **kw):
        real_write(verdict, path=str(out / "verdict.json"), **kw)

    v.run_program, v.tip_sq_errors, v.write_verdict = program, score, capture
    with tempfile.TemporaryDirectory(dir="/tmp") as work:
        cases, folders = stage(folder / "bundles", rows, work, True)
        v.grade(
            cfg, v.read_anchor()[0], 50, cases, folders, True, time.monotonic() - start
        )
    write(
        out / "results.json",
        dict(rows=evidence, elapsed=time.monotonic() - start, utc=now()),
    )


def admit(results, verdict):
    m = verdict["metrics"]
    rows = results["rows"]
    require(
        len(rows) == 8 and results["elapsed"] <= 6600, "unfinished batch or timeout"
    )
    errors = []
    for row in rows:
        require(
            row["reason"].startswith("exited 0 after ")
            and len(row["episode_mse"]) == 6,
            "incomplete reference",
        )
        errors.extend(row["episode_mse"])
    require(all(math.isfinite(e) and e >= 0 for e in errors), "invalid residual")
    rmse = math.sqrt(sum(errors) / 48)
    raw = max(0.0, 1.0 - rmse / 0.3)
    require(
        m["oracle_token"] == 1
        and m["episodes_invalid"] == 0
        and math.isclose(m["tip_rmse_mm"], rmse, abs_tol=1e-12)
        and math.isclose(m["tip_accuracy_score"], raw, abs_tol=1e-12)
        and math.isclose(verdict["rewards"]["reward"], raw, abs_tol=1e-12)
        and m["tip_accuracy_score"] >= 0.8257 * 0.89,
        "admission evidence mismatch or review line missed",
    )


def verify_panel(panel, phase):
    source, pool, built = panel["source"], panel["pool"], panel["build"]
    require(
        panel["schema"] == 1 and source == pool["source"] and source["phase"] == phase,
        "wrong panel or phase",
    )
    require(
        source["rule"] == sha(RULE) and source["files"] == sources(),
        "rule or source drift",
    )
    require(
        phase == "rehearsal" or re.fullmatch("[a-f0-9]{64}", source["rehearsal"]),
        "missing rehearsal proof",
    )
    validate_seeds(pool["seeds"], dict(seeds=[4101, 4102, 4103, *range(8001, 8201)]))
    rows = built["records"]
    require(
        [r["index"] for r in rows] == list(range(8))
        and all(
            len({r[k] for r in rows}) == 8 for k in ("motors", "geometry", "sha256")
        )
        and set().union(*(r["kinds"] for r in rows)) == KINDS,
        "coverage or identity drift",
    )
    for name, field in [
        ("pool.json", "pool"),
        ("built.json", "build"),
        ("run/results.json", "results"),
        ("run/verdict.json", "verdict"),
        ("review.json", "review"),
    ]:
        require(
            hashlib.sha256(encode(panel[field]) + b"\n").hexdigest()
            == panel["evidence"][name],
            "changed evidence",
        )
    require(
        built["pool"] == panel["evidence"]["pool.json"]
        and panel["review"]["all_checks_passed"] is True,
        "invalid selection review",
    )
    admit(panel["results"], panel["verdict"])


def seal(folder, pool, built):
    results, verdict = (
        read(folder / "run/results.json"),
        read(folder / "run/verdict.json"),
    )
    admit(results, verdict)
    review = read(folder / "review.json")
    require(
        review["reviewer"].strip()
        and review["build"] == sha(folder / "built.json")
        and review["results"] == sha(folder / "run/results.json")
        and review["verdict"] == sha(folder / "run/verdict.json")
        and review["all_checks_passed"] is True
        and review["hollowing"].strip()
        and review["cue_audit"].strip(),
        "missing independent review",
    )
    require(len(review["instruments"]) == 8, "incomplete instrument review")
    for row, audit in zip(built["records"], review["instruments"], strict=True):
        require(
            audit["package"] == row["sha256"]
            and all(
                audit[k].strip()
                for k in (
                    "pitch",
                    "jaw1",
                    "jaw2",
                    "stereo",
                    "clock",
                    "encoder",
                    "pose",
                    "blind_intervals",
                    "packet_comparison",
                    "coverage",
                    "uncertainty",
                )
            ),
            "incomplete visibility evidence",
        )
    panel = dict(
        schema=1,
        sealed=now(),
        source=pool["source"],
        pool=pool,
        build=built,
        results=results,
        verdict=verdict,
        review=review,
        evidence={
            p: sha(folder / p)
            for p in (
                "pool.json",
                "built.json",
                "run/verdict.json",
                "run/results.json",
                "review.json",
            )
        },
    )
    verify_panel(panel, pool["source"]["phase"])
    write(folder / "panel.json", panel)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("inventory", "draw", "build", "run", "seal"))
    p.add_argument("work", type=Path)
    p.add_argument("--phase", choices=("rehearsal", "official"))
    p.add_argument("--registration")
    p.add_argument("--image")
    p.add_argument("--pool-commit")
    args = p.parse_args()
    os.umask(0o077)
    root = args.work.resolve()
    if args.action == "inventory":
        inventory(root)
        return
    require(
        args.phase
        and re.fullmatch("[a-f0-9]{40}", args.registration or "")
        and re.fullmatch("sha256:[a-f0-9]{64}", args.image or ""),
        "registration and image required",
    )
    folder = root / args.phase
    source = dict(
        rule=sha(RULE),
        files=sources(),
        phase=args.phase,
        registration=args.registration,
        image=args.image,
        inventory=sha(root / "inventory.json"),
        verifier=sha(ROOT / "verify.py"),
    )
    excluded = read(root / "inventory.json")
    if args.phase == "official":
        past = root / "rehearsal/panel.json"
        old = read(past)
        require(
            old["source"] == dict(source, phase="rehearsal"), "rehearsal source differs"
        )
        verify_panel(old, "rehearsal")
        source["rehearsal"] = sha(past)
        excluded["seeds"].extend(old["pool"]["seeds"])
        for row in old["build"]["records"]:
            for field in ("motors", "geometry"):
                excluded[field].append(row[field])
    if args.action == "draw":
        draw(folder, source, excluded)
        return
    pool = read(folder / "pool.json")
    require(
        pool["source"] == source
        and re.fullmatch("[a-f0-9]{40}", args.pool_commit or "")
        and args.pool_commit != args.registration,
        "candidate list commit or source mismatch",
    )
    validate_seeds(pool["seeds"], excluded)
    cfg = read(ROOT / "grader_config.json")
    check_config(cfg)
    os.environ["ALE_STAGE_DIR"] = str(ROOT)
    import verify as v

    if args.action == "build":
        records = build(folder, pool["seeds"], excluded, cfg, v)
        write(
            folder / "built.json",
            dict(
                records=records,
                pool=sha(folder / "pool.json"),
                commit=args.pool_commit,
                utc=now(),
            ),
        )
        return
    built = read(folder / "built.json")
    require(
        built["pool"] == sha(folder / "pool.json")
        and built["commit"] == args.pool_commit,
        "pool or candidate list commit changed",
    )
    for i, r in enumerate(built["records"]):
        require(
            r["index"] == i and r["sha256"] == sha(folder / "bundles" / f"{i}.zip"),
            "bundle mismatch",
        )
    if args.action == "run":
        run(folder, built["records"], v, cfg)
    else:
        seal(folder, pool, built)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"selection stopped: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
