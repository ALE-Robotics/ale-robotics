"""Verify stage (root, separate verification sandbox): re-simulate every submitted plan on its hidden scene
(tests/ref/layouts.json) with exactly the public simulator code (tests/sorter = the payload's sorter package) and
score each run with the public rule (sorter/score.py): pieces that passed through their own hole.

Nothing the agent wrote is trusted beyond the plan numbers: each plan file is size-checked, opened without following
symlinks, parsed as plain JSON and validated by sorter/plan.py.

Two profiles (tests/README.md):
  * graded (every submission without the privileged token): each scene with a valid plan is run on its four hidden
    units (layouts.json "units": the scene's start state and calibration error with each unit's physics), sixteen
    runs in unit-major order, each in a fresh worker process (single-threaded SuperDex, bit-reproducible), four at a
    time. A piece counts when it passed on all four units of its scene and no run of the scene went non-finite or
    failed; scene score = counted / 11; the reward is the mean of the four scene scores itself (the fraction of the 44
    pieces that count; anchor.json's block "graded", value 1.0 and full_at 1.0, records that absolute scale).
    grader_config.json "unit_rule" = "mean" is the registered alternative (scene score = the mean over the four units
    of passed / 11).
  * rated (submission/.oracle_token whose sha256 equals tests/ref/oracle_token.sha256): the privileged reference's
    stored plans on unit 0 (the scene's original hidden physics), four runs; fraction = its rated items
    (tests/ref/rated_items.json) passed / their number, and the reward is that fraction itself (anchor.json records
    what the reference measured on its rated items, its value and the full_at of its re-validation).
A run that has not returned when the grading budget (grader_config.json) ends is a task error, never a zero.
"""

import hashlib
import json
import math
import multiprocessing as mp
import os
import stat
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from robotics_grader import fail, ratio_rewards, read_anchor, stage_config, write_verdict, zero_verdict  # noqa: E402
from robotics_grader.stage import agent_home  # noqa: E402

INSTANCES = ["inst_a", "inst_b", "inst_c", "inst_d"]
N_PIECES = 11
N_UNITS = 4
TOKEN_MAX_BYTES = 256
UNIT_RULES = ("every", "mean")


def log(msg):
    print("[verify] " + msg, file=sys.stderr, flush=True)


def read_plan(sub_dir, inst):
    """Return (waypoints, None) or (None, reason). Never follows symlinks, never raises."""
    from sorter import plan as P
    path = os.path.join(sub_dir, "plans", inst + ".json")
    try:
        for p in (sub_dir, os.path.join(sub_dir, "plans")):
            if not stat.S_ISDIR(os.lstat(p).st_mode):
                return None, "submission path is not a plain directory"
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        return None, "missing"
    except OSError:
        return None, "unreadable or a symlink"
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None, "not a regular file"
        if st.st_size > P.MAX_BYTES:
            return None, "too large"
        data = b""
        while len(data) <= P.MAX_BYTES:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            data += chunk
    finally:
        os.close(fd)
    try:
        wps = P.parse_bytes(data)
    except P.PlanError as exc:
        return None, "invalid plan: " + str(exc)[:160]
    except Exception as exc:  # any parser surprise is the agent's invalid input, never a task error
        return None, "invalid plan (%s)" % type(exc).__name__
    return [(list(map(float, p)), list(map(float, q)), list(map(float, f))) for p, q, f in wps], None


def token_state(sub_dir):
    """(privileged, mismatch): submission/.oracle_token (a regular file, not a symlink, at most 256 bytes) against
    tests/ref/oracle_token.sha256. Anything else is the graded profile; a token that does not match changes nothing
    but the metric oracle_token_mismatch."""
    path = os.path.join(sub_dir, ".oracle_token")
    try:
        want = open(os.path.join(HERE, "ref", "oracle_token.sha256")).read().strip()
    except OSError:
        fail("tests/ref/oracle_token.sha256 is missing")
    try:
        st = os.lstat(path)
    except OSError:
        return False, False
    if not stat.S_ISREG(st.st_mode) or st.st_size > TOKEN_MAX_BYTES:
        return False, True
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
        try:
            tok = os.read(fd, TOKEN_MAX_BYTES + 1)
        finally:
            os.close(fd)
    except OSError:
        return False, True
    got = hashlib.sha256(tok.strip()).hexdigest()
    return got == want, got != want


def load_layouts():
    """The hidden scenes; each scene's "physics" must equal its unit 0 (a task error otherwise)."""
    with open(os.path.join(HERE, "ref", "layouts.json")) as fh:
        layouts = json.load(fh)
    for inst in INSTANCES:
        sc = layouts.get(inst)
        if not isinstance(sc, dict) or not isinstance(sc.get("units"), list) or len(sc["units"]) != N_UNITS:
            fail("%s: the hidden scene has no four units" % inst)
        if sc["units"][0] != sc.get("physics"):
            fail("%s: unit 0 differs from the scene's physics" % inst)
    return layouts


def run_layout(layouts, inst, k):
    sc = layouts[inst]
    return {"pieces": sc["pieces"], "box": sc["box"], "calibration": sc["calibration"], "physics": sc["units"][k]}


def _worker(args):
    inst, k, layout, wps = args
    import numpy as np
    from sorter import world as W
    t0 = time.time()
    res = W.run_plan(layout, [(np.array(p), np.array(q), np.array(f)) for p, q, f in wps])
    res["wall_s"] = time.time() - t0
    return inst, k, res


def simulate(jobs, budget, t0):
    """Run the jobs (inst, k, layout, waypoints) four at a time, each in a fresh process. Returns (results, errors)
    keyed by (inst, k). A job still running when the budget ends is a task error."""
    results, errors = {}, {}
    if not jobs:
        return results, errors
    ctx = mp.get_context("spawn")
    pool = ctx.Pool(processes=min(4, len(jobs)), maxtasksperchild=1)
    try:
        pending = [pool.apply_async(_worker, (j,)) for j in jobs]
        for job, fut in zip(jobs, pending):
            left = budget - (time.time() - t0)
            try:
                inst, k, res = fut.get(timeout=max(1.0, left))
                results[(inst, k)] = res
                log(run_line(inst, k, res))   # as each run returns, so that the log keeps what a cut-off verify did
            except mp.TimeoutError:
                fail("%s unit %d had not returned when the grading budget of %.0f s ended (an infrastructure fault: "
                     "the budget is sized so that no valid plan exhausts it)" % (job[0], job[1], budget))
            except Exception as exc:
                errors[(job[0], job[1])] = type(exc).__name__
                log("%s u%d: simulation failed (%s)" % (job[0], job[1], type(exc).__name__))
    finally:
        pool.terminate()
        pool.join()
    return results, errors


def run_line(inst, k, r):
    return "%s u%d: passed %d/%d %s state %s wall %.1f s%s" % (
        inst, k, int(r["passed"]), N_PIECES, json.dumps({n: (v["passed"], v["entry"]) for n, v in r["pieces"].items()}),
        r.get("state_sha256", "")[:16], float(r.get("wall_s", 0.0)), " NONFINITE" if r.get("nonfinite") else "")


def main():
    t0 = time.time()
    # Refuse to grade on a machine whose numerics differ from the reference: its scores would not be comparable
    # (sorter/numerics.py). Raising here makes the run a task error, never a score.
    from sorter import numerics
    numerics.check()
    log("numerics match the reference (OpenBLAS Haswell kernels, NumPy X86_V3, box SDF, physics probe)")
    config = stage_config()
    anchor, meta = read_anchor()
    budget = float(config.get("grading_budget_s", 9600))
    unit_rule = config.get("unit_rule", "every")
    if unit_rule not in UNIT_RULES:
        fail("grader_config.json unit_rule %r is not one of %s" % (unit_rule, UNIT_RULES))
    layouts = load_layouts()
    sub_dir = os.path.join(agent_home(), "submission")
    if not os.path.isdir(sub_dir) or os.path.islink(sub_dir):
        write_verdict(zero_verdict(reason="no submission directory", anchored=anchor is not None))
        return
    privileged, mismatch = token_state(sub_dir)
    if mismatch:
        log("an .oracle_token that does not match was ignored")
    plans, reasons = {}, {}
    for inst in INSTANCES:  # snapshot every plan before any simulation
        plans[inst], reasons[inst] = read_plan(sub_dir, inst)
        log("%s: %s" % (inst, "valid, %d waypoints" % len(plans[inst]) if plans[inst] is not None else reasons[inst]))
    units = [0] if privileged else list(range(N_UNITS))
    jobs = [(inst, k, run_layout(layouts, inst, k), plans[inst]) for k in units for inst in INSTANCES
            if plans[inst] is not None]
    log("profile %s: %d runs (%d scenes with a valid plan x %d unit%s), four at a time; budget %.0f s" % (
        "rated" if privileged else "graded", len(jobs), sum(p is not None for p in plans.values()), len(units),
        "" if len(units) == 1 else "s", budget))
    results, errors = simulate(jobs, budget, t0)

    extra = {"profile_rated": 1.0 if privileged else 0.0, "oracle_token_mismatch": 1.0 if mismatch else 0.0,
             "plans_valid": float(sum(p is not None for p in plans.values()))}
    passed = {}   # (inst, k) -> set of passed piece names
    for inst in INSTANCES:
        for k in units:
            r = results.get((inst, k))
            if r is not None:
                passed[(inst, k)] = {n for n, v in r["pieces"].items() if v["passed"]}
                extra["%s_u%d_passed" % (inst, k)] = float(len(passed[(inst, k)]))
                extra["%s_u%d_nonfinite" % (inst, k)] = 1.0 if r.get("nonfinite") else 0.0
                extra["%s_u%d_wall_s" % (inst, k)] = round(float(r.get("wall_s", 0.0)), 1)
            if (inst, k) in errors:
                extra["%s_u%d_sim_error" % (inst, k)] = 1.0
    n_unit0 = sum(len(passed.get((inst, 0), ())) for inst in INSTANCES)
    extra["fraction_passed_unit0"] = n_unit0 / float(N_PIECES * len(INSTANCES))

    if privileged:
        with open(os.path.join(HERE, "ref", "rated_items.json")) as fh:
            rated = json.load(fh)["items"]
        total = sum(len(rated[inst]) for inst in INSTANCES)
        hit = 0
        for inst in INSTANCES:
            r = results.get((inst, 0))
            ok = r is not None and not r.get("nonfinite")
            h = sum(1 for n in rated[inst] if ok and n in passed.get((inst, 0), ()))
            hit += h
            log("%s: rated items passed %d/%d" % (inst, h, len(rated[inst])))
        extra["rated_items_passed"] = float(hit)
        extra["rated_items_total"] = float(total)
        measured = hit / float(total)
        extra["grading_wall_s"] = round(time.time() - t0, 1)
        verdict = ratio_rewards(measured, anchor, cap=config.get("scoring_cap", 1.5), higher_is_better=True,
                                metric_name=meta.get("metric", "fraction_pieces_counted"), extra=extra,
                                full_at=meta.get("full_at", 1.0))
        write_verdict(verdict)
        log("rated profile: %d/%d rated items, measured=%.5f anchor=%s reward=%.4f" % (
            hit, total, measured, anchor, verdict["rewards"]["reward"]))
        return

    counted, three, mean_units = {}, {}, {}
    for inst in INSTANCES:
        have = [k for k in units if (inst, k) in results]
        full = len(have) == N_UNITS and not any(results[(inst, k)].get("nonfinite") for k in have)
        counted[inst] = [n for n in sorted(results[(inst, 0)]["pieces"]) if all(n in passed[(inst, k)] for k in have)] \
            if full else []
        three[inst] = [n for n in sorted(results[(inst, 0)]["pieces"]) if sum(n in passed[(inst, k)] for k in have) >= 3] \
            if full else []
        mean_units[inst] = sum(len(passed.get((inst, k), ())) for k in units) / float(N_UNITS)
        extra["%s_counted" % inst] = float(len(counted[inst]))
        if plans[inst] is not None:
            log("%s: counted %d/%d (passed on every unit)%s" % (inst, len(counted[inst]), N_PIECES,
                                                                 "" if full else " - a run failed or went non-finite"))
    n_all = float(N_PIECES * len(INSTANCES))
    fraction_counted = sum(len(v) for v in counted.values()) / n_all
    extra["fraction_passed_mean_units"] = sum(mean_units.values()) / n_all
    extra["fraction_passed_3_of_4"] = sum(len(v) for v in three.values()) / n_all
    extra["grading_wall_s"] = round(time.time() - t0, 1)
    if unit_rule == "every":
        measured, name = fraction_counted, meta.get("metric", "fraction_pieces_counted")
    else:
        extra["fraction_pieces_counted"] = fraction_counted
        measured, name = extra.pop("fraction_passed_mean_units"), "fraction_passed_mean_units"
    graded = meta.get("graded") if isinstance(meta.get("graded"), dict) else {}
    g_anchor = None if graded.get("value") is None else float(graded["value"])
    verdict = ratio_rewards(measured, g_anchor, cap=config.get("scoring_cap", 1.5), higher_is_better=True,
                            metric_name=name, extra=extra, full_at=float(graded.get("full_at", 1.0)))
    write_verdict(verdict)
    log("graded profile (unit rule %s): counted %d/44, unit 0 %d/44, mean over units %.2f/44, at least 3 of 4 %d/44; "
        "reward=%.4f" % (unit_rule, sum(len(v) for v in counted.values()), n_unit0, sum(mean_units.values()),
                         sum(len(v) for v in three.values()), verdict["rewards"]["reward"]))


if __name__ == "__main__":
    main()
