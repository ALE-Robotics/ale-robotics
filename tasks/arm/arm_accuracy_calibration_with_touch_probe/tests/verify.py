"""Hidden grader for arm_accuracy_calibration_with_touch_probe.

Reads one submission per graded unit, /home/user/submission/<unit id>.json (numbers only: the
predicted tool-tip position and the predicted positions of the camera-frame points for each of
the unit's published acceptance conditions, and three job programs, lists of joint targets;
submission_format.py), and compares it with the true unit in the grader's own copy of the cell
(calib_cell.py, cell_camera.py, arm_model.py, cell_data.py, hidden/units.json). A unit is accepted
when the 95th percentile and the largest error of both tests are inside the limits of cell_data.py
and its three job programs, each run once in the grader's simulator (calib_cell.run_job: process_c
mounted, the unit's gauge plate in its cell; the cold program on the true unit as measured from
every link at T_AMBIENT, the warm one on it from the unit's published warm start temperatures, the
serviced one cold on the unit after its service, calib_cell.serviced; each with its own repeatability
stream), have done every bore before any contact. The predictions and the cold and warm jobs are
graded on the unit as first measured, before its service.

Metric `accepted_unit_fraction` (higher is better): accepted units / units.

Nothing of the submission is executed: the job programs are data, joint targets that the simulator
moves the true unit to. Each file is opened without following a link, must be a regular file of at
most submission_format.MAX_BYTES, and must parse as the strict submission of submission_format.py
(a file without the warm or the serviced program does not); a unit whose file fails any of that, exceeds the job
work limit or misses an acceptance limit, is not accepted and the others are graded as usual.
Unexpected simulation errors stop verification. Separate verifier sandbox: no agent code
has run here.
"""
import json
import os
import stat
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

import arm_model as am  # noqa: E402
import calib_cell as cc  # noqa: E402
import submission_format as sf  # noqa: E402
from robotics_grader import ratio_rewards, read_anchor, stage_config, write_verdict, zero_verdict  # noqa: E402

HOME = os.environ.get("ALE_HOME", "/home/user")
METRIC = "accepted_unit_fraction"
K_POINTS = len(cc.ACCEPT_CAM_POINTS)


def read_file(dfd, name):
    """Bytes of a regular file in the submission folder, never following a link; (None, why) otherwise."""
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
    except OSError:
        return None, "no regular file"
    try:
        info = os.fstat(fd)
        if info.st_size > sf.MAX_BYTES:
            return None, "too large"
        if not stat.S_ISREG(info.st_mode):
            return None, "not a regular file"
        chunks, total = [], 0
        while total <= sf.MAX_BYTES:
            block = os.read(fd, 65536)
            if not block:
                break
            chunks.append(block)
            total += len(block)
        if total > sf.MAX_BYTES:
            return None, "larger than {} bytes".format(sf.MAX_BYTES)
        return b"".join(chunks), None
    finally:
        os.close(fd)


JOBS = (("job", False, False), ("job_warm", True, False), ("job_serviced", False, True))   # key, warm, serviced


def run_jobs(unit, programs):
    """The three programs run once (each its own repeatability stream 0): the cold and the warm one on the true
    unit (the warm one from the published warm start), the serviced one on the unit after its service. Returns
    {key: result} with every result's bores_done, jammed, jam_row, jam_object, rows_run (and poses)."""
    out = {}
    after = cc.serviced(unit)
    for (key, warm, service), rows in zip(JOBS, programs):
        try:
            out[key] = cc.run_job(after if service else unit, np.array(rows, dtype=float), stream=0, warm=warm)
        except cc.JobTooComplex:
            out[key] = dict(bores_done=0, jammed=True, jam_row=-1, jam_object="(the check's work limit)", rows_run=0)
    return out


def read_unit(data):
    args = json.dumps([cc.N_ACCEPT, K_POINTS, [list(am.Q_MIN), list(am.Q_MAX)]])
    try:
        parsed = subprocess.run([sys.executable, "-I", "-S", os.path.join(HERE, "read_unit.py"), args],
                                input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
    except subprocess.TimeoutExpired:
        raise ValueError("response parsing timed out") from None
    if parsed.returncode == 2:
        raise ValueError("invalid response")
    parsed.check_returncode()
    return json.loads(parsed.stdout)


def grade(units, folder):
    """Per unit: (accepted, [tip p95, tip max, camera p95, camera max] in mm or None, {"job": result,
    "job_warm": result, "job_serviced": result} or None, reason)."""
    out = {}
    try:
        dfd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        for uid, seed in units.items():
            data, why = read_file(dfd, "{}.json".format(uid))
            if data is None:
                out[uid] = (False, None, None, why)
                continue
            try:
                tip, cam, *programs = read_unit(data)
            except ValueError as exc:
                out[uid] = (False, None, None, str(exc)[:120])
                continue
            # The parser has already checked shapes, numeric bounds and joint limits.
            # Fail verification if the trusted model cannot evaluate a valid record.
            unit = cc.draw_unit(seed)
            tip_err, cam_err = cc.acceptance_errors_from_predictions(np.array(tip), np.array(cam), unit)
            if not (np.all(np.isfinite(tip_err)) and np.all(np.isfinite(cam_err))):
                raise ValueError("the cell returned nonfinite errors for validated predictions")
            figures = [float(np.percentile(tip_err, 95) * 1e3), float(tip_err.max() * 1e3),
                       float(np.percentile(cam_err, 95) * 1e3), float(cam_err.max() * 1e3)]
            res = run_jobs(unit, programs)
            ok = cc.accepted(tip_err, cam_err) and all(cc.job_passed(r) for r in res.values())
            out[uid] = (ok, figures, res, "")
    finally:
        os.close(dfd)
    return out


def main():
    t0 = time.time()
    config = stage_config()
    anchor, meta = read_anchor()
    anchored = anchor is not None
    with open(os.path.join(HERE, "hidden", "units.json")) as handle:
        units = json.load(handle)["graded"]
    result = grade(units, os.path.join(HOME, "submission"))
    if result is None:
        write_verdict(zero_verdict(reason="no submission folder", anchored=anchored))
        return
    measured = sum(1 for r in result.values() if r[0]) / float(len(units))
    extra = {"units": float(len(units)), "units_with_a_valid_submission": float(sum(1 for r in result.values() if r[1] is not None)),
             "grading_seconds": round(time.time() - t0, 2)}
    extra["bores_done"] = float(sum(job["bores_done"] for _, _, jobs, _ in result.values()
                                     if jobs is not None for job in jobs.values()))
    extra["jobs_jammed"] = float(sum(job["jammed"] for _, _, jobs, _ in result.values()
                                     if jobs is not None for job in jobs.values()))
    verdict = ratio_rewards(measured, anchor, cap=config.get("scoring_cap", 1.5), higher_is_better=True,
                            metric_name=METRIC, extra=extra, full_at=meta.get("full_at", 1.0))
    write_verdict(verdict, diagnostic="accepted unit fraction {:.4f}".format(measured))
    print("[grader] {}={:.4f} anchor={} reward={:.3f} {:.1f}s".format(
        METRIC, measured, anchor, verdict["rewards"]["reward"], time.time() - t0), file=sys.stderr)


if __name__ == "__main__":
    main()
