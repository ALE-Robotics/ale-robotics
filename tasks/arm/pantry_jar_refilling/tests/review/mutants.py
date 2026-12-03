"""Mutants of the privileged reference, and degenerate controllers (a maintainer's tool; the grader never runs it).

Each mutant is the reference (solution/oracle/reference.py) with one thing a controller could get wrong or do
differently, in process on the environment as the grader builds it (the credit is tests/episode.py's). They read
the simulation's state (they are upper bounds, not attempts at the task) except where a line says what they read
from the observation instead.

  reference       the reference as it is (expected: every episode 1.0)
  resid           every target (the jar to hold, a lid's axis, a lid on the counter, a piece to pick, a neck to drop
                  into or to set a lid on, a held lid's place in the hand) taken RESIDUAL_MM off in a horizontal
                  direction drawn per object and run: a controller that has calibrated its cameras on site to that
                  accuracy (--residual-mm; --repeat draws)
  calib_fixed     every target taken where the overhead camera's calibration on file puts it (the pixel of the true
                  point back-projected through the pose on file onto the point's height): a controller that trusts
                  T_world_overhead
  card_fixed      the same through the overhead camera's nominal pose (the equipment sheets'): what a controller gets
                  that takes the camera to be where the sheet puts it, or "corrects" the pose on file by its offset
  calib_wrist     every target taken where the wrist camera's calibration on file puts it, seen from VIEW_M straight
                  above (the left hand's camera for the jar it holds, the right hand's for the rest)
  close_by_wrench the reference, except how it closes a lid: it turns at one constant speed (CLOSE_RATE rad per step
                  for --speed 1, twice that for --speed 2), and it stops when the right wrist's observed torque about
                  the vertical (the observation's wrench: noise and the episode's zero offset), less a tare read
                  while the hand holds the lid on the neck before turning, exceeds TORQUE_STOP N m in two
                  consecutive steps. No truth enters the closing turn's speed or its stop. Recorded per jar: the
                  graded seat peak, the tared torque at the stop, the torque while running
  nopieces        opens and closes each listed jar, never touches the tray
  noclose         opens and refills each listed jar, leaves its lid on the counter
  onejar          only the first listed jar, then done
  hold            a do-nothing controller (both hands open and still) to the step limit (no privilege)
  done0           says done at step 0 (no privilege)
  random          random Cartesian steps for 3000 steps, then done (no privilege)

    python3 -B tests/review/mutants.py --out OUT.json [--mutants a,b] [--episodes tests/hidden/episodes.json]
        [--units tests/units.json] [--bench N] [--workers 4] [--repeat 1] [--residual-mm 0.3] [--speed 1]

`--bench N` adds development lists 0..N-1 of the commissioning units (environment/commission_service/bench.json)
to the episodes. Needs the task image's Python (see select_set.py). Prints counts and means only; per-episode
records (with seeds) go to OUT.json.
"""

import argparse
import hashlib
import json
import math
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
ORACLE = os.path.join(TASK, "solution", "oracle")
BENCH = os.path.join(TASK, "environment", "commission_service", "bench.json")
sys.dont_write_bytecode = True
ENV = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "MUJOCO_GL": "osmesa",
       "PYOPENGL_PLATFORM": "osmesa"}
MUTANTS = ("reference", "resid", "calib_fixed", "card_fixed", "calib_wrist", "close_by_wrench", "nopieces", "noclose",
           "onejar", "hold", "done0", "random")
VIEW_M = 0.15
CLOSE_RATE = 0.018                # rad per step: the reference's own turn near the seat (0.12 x 0.15)
TORQUE_STOP = 1.0                 # N m above the tare
TARE_STEPS = 10


def bench_seed(unit, number):
    d = hashlib.blake2b(("pantry_jar_refilling commissioning|%s|%d" % (unit, int(number))).encode(), digest_size=8)
    return int.from_bytes(d.digest(), "little")


def _episode(args):
    mutant, unit_id, unit, seed, rep, opt = args
    os.environ.update(ENV)
    for p in (ORACLE,):
        if p not in sys.path:
            sys.path.insert(0, p)
    import numpy as np

    import episode as EP
    import jar_env as E
    import jar_sim as S
    import reference as REF

    env = E.JarEnv(unit, unit_id, render=False)
    ep = EP.Episode(env, seed)
    ep.reset()
    w = env.w
    extra = {}

    # ---------------------------------------------------------------------------------- degenerate controllers
    if mutant in ("hold", "done0", "random"):
        rng = np.random.default_rng([seed % 2 ** 32, seed >> 32, 71, rep])
        done, n = False, 0
        while not done:
            if mutant == "done0":
                act = dict(EP.hold_action(), done=True)
            elif mutant == "random" and n < 3000:
                act = {"cams": 0}
                for s in ("l", "r"):
                    act[s] = list(rng.uniform(-0.03, 0.03, 3)) + list(rng.uniform(-0.1, 0.1, 3)) + \
                        [float(rng.choice([-1, 1]))]
            elif mutant == "random":
                act = dict(EP.hold_action(), done=True)
            else:
                act = EP.hold_action()
            _o, done, _ = ep.step(act)
            n += 1
        return record(mutant, unit_id, seed, rep, opt, ep.score(), env, extra, "ok")

    # ---------------------------------------------------------------------------------- what the mutant "sees"
    def calib_shift(cam, X, card=False):
        """Where a believed camera pose puts the point X (the pixel of the true camera, back-projected through the
        believed pose onto X's height), less X. Believed: the calibration on file (true times the unit's error) or,
        with `card`, the nominal pose (the pose on file with the unit's offset taken out)."""
        dT = env.calib[cam]
        if card:
            dT = dT @ np.linalg.inv(S.calib_matrix((unit.get("offset") or {}).get(cam)))
        if cam.startswith("wrist"):
            T = np.eye(4)                                            # straight down from VIEW_M above X
            T[:3, :3] = np.diag([1.0, -1.0, -1.0])
            T[:3, 3] = np.asarray(X, float) + [0.0, 0.0, VIEW_M]
        else:
            T = env.camera_pose(cam) @ np.linalg.inv(env.calib[cam])  # the true pose
        c = T[:3, :3].T @ (np.asarray(X, float) - T[:3, 3])          # X in the true camera's frame
        Tb = T @ dT                                                  # the believed pose
        d = Tb[:3, :3] @ c                                           # the same pixel's ray, believed
        s = (X[2] - Tb[2, 3]) / d[2]
        Xb = Tb[:3, 3] + s * d
        return np.array([Xb[0] - X[0], Xb[1] - X[1], 0.0])

    rng = np.random.default_rng([seed % 2 ** 32, seed >> 32, 97, rep])
    resid_dir = {}

    def shift(key, X, side="r"):
        if mutant == "resid":
            if key not in resid_dir:
                a = rng.uniform(0, 2 * math.pi)
                resid_dir[key] = np.array([math.cos(a), math.sin(a), 0.0]) * opt["residual_mm"] * 1e-3
            return resid_dir[key]
        if mutant == "calib_fixed":
            return calib_shift("overhead", X)
        if mutant == "card_fixed":
            return calib_shift("overhead", X, card=True)
        if mutant == "calib_wrist":
            return calib_shift("wrist_l" if side == "l" else "wrist_r", X)
        return np.zeros(3)

    seeing = mutant in ("resid", "calib_fixed", "card_fixed", "calib_wrist")
    jar_body = {b: j for j, b in enumerate(w.jar)}
    lid_body = {b: j for j, b in enumerate(w.lid)}
    lid_body.update({b: j for j, b in enumerate(w.lidf)})
    piece_body = {b: i for i, b in enumerate(w.pieces)}

    class SeenXpos(object):
        def __init__(self, real):
            self.real = real

        def __getitem__(self, b):
            X = self.real[b]
            if isinstance(b, (int, np.integer)):
                b = int(b)
                if b in piece_body:
                    return X + shift(("piece", piece_body[b]), X)
                if b in lid_body:
                    return X + shift(("lid", lid_body[b]), X)
                if b in jar_body:
                    return X + shift(("jar", jar_body[b]), X, "l")
            return X

    class SeenData(object):
        def __init__(self, d):
            self.__dict__["_d"] = d
            self.__dict__["xpos"] = SeenXpos(d.xpos)

        def __getattr__(self, k):
            return getattr(self._d, k)

    class SeenWorld(object):
        """The world as the mutant sees it: positions of jars, lids and pieces with its error; the rest is true."""

        def __init__(self, real):
            self.__dict__["_w"] = real
            self.__dict__["d"] = SeenData(real.d)

        def __getattr__(self, k):
            return getattr(self._w, k)

        def jar_pos(self, j):
            X = self._w.jar_pos(j)
            return X + shift(("jar", j), X, "l")

        def neck_top(self, j):
            X = self._w.neck_top(j)
            return X + shift(("neck", j), X)

        def lid_pos(self, j):
            X = self._w.lid_pos(j)
            return X + shift(("lid", j), X)

    class Mutant(REF.Reference):
        def __init__(self, ep_):
            REF.Reference.__init__(self, ep_)
            if seeing:
                self.w = SeenWorld(w)
            self.last_obs = None
            self.closing = False
            self.close_log = []

        def rot_step(self, j, step_rot, fine):
            if mutant == "close_by_wrench" and self.closing:
                return CLOSE_RATE * opt["speed"]
            return REF.Reference.rot_step(self, j, step_rot, fine)

        def tz(self):
            o = self.last_obs
            return float(np.asarray(o["r"]["wrench"], float)[5]) if o is not None else 0.0

        def refill_jar(self, j):
            ww, epd = self.w, self.env.episode
            kind = self.env.unit["jars"][j]["kind"]
            need = 0 if mutant == "nopieces" else epd["refill"][kind]
            self.phase = f"hold {j}"
            self.hold_jar(j)
            self.phase = f"open {j}"
            self.wind(j, +1, ww.lid_pos(j)[2], lambda w_: not w_.engaged[j], keep=True)
            self.phase = f"lid down {j}"
            spot = np.array([REF.LID_SPOT_X, ww.jar_start[j][1] + REF.LID_SPOT_DY])
            lb = ww.lidf[j]
            lid = ww.d.xpos[lb].copy()
            self.servo_r(lid + [0, 0, 0.08], self.R.R(), 1, max_steps=40)
            R = self.top_R(self.nearest_yaw(0.0))
            self.transit_r(spot, S.TABLE_Z + S.LID_H / 2 + 0.06, R, 1)
            self.servo_r(np.array([spot[0], spot[1], S.TABLE_Z + S.LID_H / 2 + 0.004]), R, 1, speed=0.01, max_steps=60)
            for _ in range(5):
                self.tick(self.R.pos(), R, -1)
            self.servo_r(self.R.pos() + [0, 0, 0.08], R, -1, max_steps=30)
            self.phase = f"pieces {j}"
            for _ in range(need + 4):
                have = sum(1 for i in range(len(ww.pieces)) if ww.piece_in_jar(i) == j and epd["pieces"][i]["kind"] == kind)
                if have >= need:
                    break
                in_tray = [i for i in range(len(ww.pieces)) if ww.piece_in_tray(i)]
                cand = [i for i in in_tray if epd["pieces"][i]["kind"] == kind]
                if not cand:
                    break
                i = max(cand, key=lambda i: min([np.linalg.norm(ww.d.xpos[ww.pieces[i]][:2] - ww.d.xpos[ww.pieces[k]][:2])
                                                 for k in in_tray if k != i] or [1.0]))
                b = ww.pieces[i]
                Rp = ww.d.xmat[b].reshape(3, 3)
                yaw = math.atan2(Rp[1, 0], Rp[0, 0]) + math.pi / 2
                if epd["pieces"][i]["kind"] == "sugar":
                    yaw = min((yaw, yaw + math.pi / 2), key=lambda a: abs(math.sin(a)))
                top = ww.neck_top(j)
                alone = lambda i=i: not any(                                               # noqa: E731
                    ww.d.xpos[ww.pieces[k]][2] > S.TABLE_Z + 0.03 and ww.piece_in_jar(k) is None
                    and np.linalg.norm(ww.d.xpos[ww.pieces[k]] - self.R.pos()) < 0.06
                    for k in range(len(ww.pieces)) if k != i)
                self.pick_place(b, yaw, ww.d.xpos[b][2], top[:2], top[2] + 0.04, open_grip=REF.PIECE_OPEN, check=alone)
            if mutant != "noclose":
                self.close_lid(j)
            self.phase = f"let go {j}"
            self.let_go_jar()

        def close_lid(self, j):
            ww = self.w
            stop = lambda w_: w_.engaged[j] and w_.seated(j) and w_.seat_peak[j] >= REF.TORQUE_TARGET   # noqa: E731
            fine = lambda w_: w_.engaged[j] and w_.turn(j) < 0.6                                       # noqa: E731
            off_neck = lambda w_: not self.lid_on_neck(j)                                              # noqa: E731
            self.phase = f"close {j}"
            rec = {"jar": j, "tau": self.env.unit["jars"][j]["tau"], "stopped_by_torque": False}
            if mutant == "close_by_wrench":
                state = {"over": 0, "running": []}

                def stop(w_):                                   # noqa: F811 - the observed torque, not the truth
                    t = abs(self.tz() - state["tare"])
                    state["running"].append(t)
                    state["over"] = state["over"] + 1 if t > TORQUE_STOP else 0
                    if state["over"] >= 2:
                        rec.update(stopped_by_torque=True, tared_at_stop=round(t, 3), step=int(w.t))
                        return True
                    return False
            for _attempt in range(3):
                lid = ww.d.xpos[ww.lid_body(j)].copy()
                if not w.engaged[j] and w.lid_pos(j)[2] < S.TABLE_Z - 0.01:
                    break
                top = ww.neck_top(j)
                place_z = top[2] + S.LID_H / 2 + 0.002 + REF.LID_GRASP_DZ
                if not w.engaged[j]:
                    dxy = lid[:2] - ww.jar_pos(j)[:2]
                    yaw = math.atan2(dxy[1], dxy[0]) + math.pi / 2 if np.linalg.norm(dxy) > 0.02 else 0.0
                    self.pick_place(ww.lidf[j], yaw, lid[2] + REF.LID_GRASP_DZ, top[:2], place_z, lift=0.06,
                                    release_steps=0, align=True)
                if mutant == "close_by_wrench":
                    tz = []
                    for _ in range(TARE_STEPS):                 # the hand holds the lid on the neck, still
                        self.tick(self.R.pos(), self.R.R(), 1)
                        tz.append(self.tz())
                    state["tare"] = sum(tz) / len(tz)
                    self.closing = True
                r = self.wind(j, -1, place_z, stop, fine=fine, max_cycles=20 if mutant != "close_by_wrench" else 40,
                              in_hand=not w.engaged[j], abort=off_neck)
                self.closing = False
                if r >= 0:
                    break
                self.servo_r(self.R.pos() + [0, 0, 0.06], self.R.R(), -1, max_steps=30)
            if mutant == "close_by_wrench":
                run = state.get("running", [])
                rec["running_median"] = round(float(np.median(run[: max(1, len(run) // 2)])), 3) if run else None
                rec["seat_peak"] = round(float(w.seat_peak[j]), 3)
                rec["seated"] = bool(w.seated(j))
                self.close_log.append(rec)
            self.servo_r(self.R.pos() + [0, 0, 0.10], self.R.R(), -1, max_steps=30)

        def run(self):
            ww, epd = self.w, self.env.episode
            order = sorted(epd["listed"], key=lambda j: -ww.jar_start[j][1])
            if mutant == "onejar":
                order = order[:1]
            try:
                for j in order:
                    self.refill_jar(j)
                self.finish()
            except REF.Done:
                pass
            return self.ep.score()

    step0 = ep.step

    def step_rec(action):
        o, d, i = step0(action)
        ref.last_obs = o
        return o, d, i

    ep.step = step_rec
    ref = REF.Reference(ep) if mutant == "reference" else Mutant(ep)
    status = "ok"
    try:
        sc = ref.run()
    except Exception as exc:  # noqa: BLE001 - a mutant may drive the reference somewhere it cannot plan from
        status = "error: %s: %s" % (type(exc).__name__, str(exc)[:120])
        while not ep.done:
            ep.step(dict(EP.hold_action(), done=True))
        sc = ep.score()
    if mutant == "close_by_wrench":
        extra["close"] = ref.close_log
    extra["phases"] = ref.phase_log
    return record(mutant, unit_id, seed, rep, opt, sc, env, extra, status)


def record(mutant, unit_id, seed, rep, opt, sc, env, extra, status):
    out = {"mutant": mutant, "unit": unit_id, "seed": seed, "rep": rep, "opt": opt, "credit": sc["credit"],
           "status": status, "steps": int(env.t), "declared": sc.get("declared"), "penalized": sc["penalized"],
           "fallen": sc["fallen"], "off": sc["pieces_off_counter"], "unlisted": sc["unlisted_not_restored"],
           "jars": {k: {kk: v[kk] for kk in ("done", "filled", "sealed", "opened", "caught", "seated", "pieces_in",
                                             "wrong_in", "seat_peak")} for k, v in sc["jars"].items()}}
    out.update(extra)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--mutants", default="reference")
    ap.add_argument("--episodes", default=os.path.join(TESTS, "hidden", "episodes.json"))
    ap.add_argument("--no-hidden", action="store_true", help="run no episode of --episodes (only --bench)")
    ap.add_argument("--units", default=os.path.join(TESTS, "units.json"))
    ap.add_argument("--bench", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--residual-mm", type=float, default=0.3)
    ap.add_argument("--speed", type=float, default=1.0)
    a = ap.parse_args()
    for m in a.mutants.split(","):
        if m not in MUTANTS:
            raise SystemExit("no mutant %r" % m)
    with open(a.units) as f:
        units = json.load(f)["units"]
    eps = []
    if not a.no_hidden:
        with open(a.episodes) as f:
            eps = [(str(e["unit"]), int(e["seed"])) for e in json.load(f)["episodes"]]
    if a.bench:
        with open(BENCH) as f:
            dev = json.load(f)["units"]
        units = dict(units, **dev)
        eps += [(u, bench_seed(u, n)) for u in sorted(dev) for n in range(a.bench)]
    opt = {"residual_mm": a.residual_mm, "speed": a.speed}
    jobs = [(m, u, units[u], s, r, opt) for m in a.mutants.split(",") for (u, s) in eps
            for r in range(a.repeat if m in ("resid", "random") else 1)]
    with multiprocessing.get_context("spawn").Pool(a.workers, maxtasksperchild=1) as pool:
        res = pool.map(_episode, jobs, chunksize=1)
    table = {}
    for m in a.mutants.split(","):
        mine = [r for r in res if r["mutant"] == m]
        table[m] = {"mean": round(sum(r["credit"] for r in mine) / len(mine), 4),
                    "at_1": sum(r["credit"] == 1.0 for r in mine), "n": len(mine),
                    "errors": sum(not r["status"].startswith("ok") for r in mine),
                    "by_unit": {u: round(sum(r["credit"] for r in mine if r["unit"] == u)
                                         / max(1, sum(r["unit"] == u for r in mine)), 3)
                                for u in sorted({r["unit"] for r in mine})}}
        print("%-16s mean %.3f  at 1.0: %d of %d  errors %d  %s" % (
            m, table[m]["mean"], table[m]["at_1"], table[m]["n"], table[m]["errors"], table[m]["by_unit"]), flush=True)
    with open(a.out, "w") as f:
        json.dump({"opt": opt, "table": table, "episodes": res}, f, indent=1)


if __name__ == "__main__":
    main()
