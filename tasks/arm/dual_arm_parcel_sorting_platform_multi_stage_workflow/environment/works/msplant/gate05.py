"""Gate of the control stage: the acceptance run of the agent's controller on the bench.

The controller runs in the agent's own process and talks to the bench (`bench.Bench`) only: it starts the run, asks
for one job at a time, drives the robot with module frames through `step`, and ends each job with `job_report`
(done, or declined). Jobs (drawn on the TRUE robot when the stage opens, one list per attempt number, `make_jobs`):
  reach    bring the arm's tool site to a pose and hold it: within 5 mm and 3 deg for 1.0 s of consecutive ticks
  line     bring the tool to the job's start pose, then move it along the straight segment to its end pose at 0.25 m/s
           (every tick within 5 mm of the segment and 3 deg of the job's orientation, the travel time within +-30 % of
           length / speed), then hold the end pose for 0.5 s without a break; the tool's first arrival at the end
           after it was at the start decides the job. A segment's direction is drawn among the directions in
           which the arm can move its tool without turning it (any number of joints), and the segment is drawn only
           when the works' own inverse kinematics on the true robot follows it within LINE_FEAS_POS / LINE_FEAS_ANG; a
           line is never replaced by an easier job
  either kind with the check weight clipped on (the works put it on when they serve the job and take it off after the
           step call in which the job ended, never inside a step)
  some reach targets lie out of the robot's reach (by the works' own kinematics on the true robot, 4 to 10 cm
           beyond the farthest tool position), with or without the weight: a decline is credited when the tool
           moved less than DECLINE_MOVE (5 mm) AND turned less than DECLINE_TURN (3 deg) from its pose when the job
           was served
What an attempt holds is drawn from its key (`draw_plan`): N_JOBS jobs; the number of targets out of reach in
DECLINE_RANGE (at least one per arm, each with or without the weight); for each arm at least one job of every
reachable kind (BASE_KINDS); the rest reachable jobs of EXTRA_KINDS on an arm drawn for each; then the order of all
of them, by a keyed permutation. The same key gives the same plan on every design. Every job has a time limit
(simulated). A self-contact, a hard-stop
hit or a module protection ends the run; so does stepping for more than IDLE_GAP_S of simulated time in one gap
between jobs (the count restarts at every next_job). Jobs not served by then count as failed. Nothing of the outcome
depends on wall-clock time: the works' own guard (WALL_GUARD_S of wall time spent inside the bench's calls of one
run) ends a run only as a fault of the works. Judged on the true tool poses, recorded every tick of a job.

q5 = (share of reachable jobs done) x max(0, J), J = Youden's index of the declines (declined unreachable share +
attempted reachable share - 1); pass at q5 >= 0.6. The agent learns pass or fail and the kinds of failed jobs.
"""
import math

import numpy as np

from .answers import Description, load_calibration, public_structure
from .geom import R_from_quat, angle_between, quat_from_R, rot_axis
from .keyed import Stream
from .kin import Kin
from .plant import bench_model, load_bundle

ITEMS = ["job_reach", "job_reach_weighted", "job_line", "job_line_weighted", "job_decline", "job_declined_reachable",
         "run_self_contact", "run_stop", "run_protection", "run_not_finished"]
GATE = {"stage": 5, "key": "control", "items": ITEMS, "child_entries": []}      # no parser child: the bench judges
TOL_POS = 0.005
TOL_ANG = math.radians(3.0)
HOLD_REACH_S = 1.0
HOLD_LINE_S = 0.5
LINE_SPEED = 0.25
LINE_TIME_TOL = 0.30
DECLINE_MOVE = 0.005
DECLINE_TURN = math.radians(3.0)
TIME_REACH_S = 8.0
TIME_LINE_EXTRA_S = 8.0
PASS_Q = 0.6
IDLE_GAP_S = 20.0
WALL_GUARD_S = 3600.0
ATTEMPT_NUMBERS = 5
LINE_LENGTH_M = (0.08, 0.15)
LINE_FEAS_POS = 0.0015
LINE_FEAS_ANG = math.radians(1.0)
JOBS_SEAL = "plant/control_jobs.json"
JOBS_FORMAT = "ms-control-jobs/1"
N_JOBS = 18
DECLINE_RANGE = (2, 6)
BASE_KINDS = [("reach", False), ("reach", True), ("line", False), ("line", True)]
EXTRA_KINDS = [("reach", False), ("reach", True), ("line", False)]
Q_MARGIN = 0.15
CLEAR_TARGET = 0.010
CLEAR_PATH = 0.005
TORQUE_SHARE = 0.6


def on_open(ctx):
    """When the stage opens: the job lists of every attempt number are drawn on the true robot and sealed (a draw
    that fails is a fault of the works), and the acceptance procedure is delivered."""
    from .gate04 import unit_dir_of
    from .manual import acceptance_procedure
    unit_dir = unit_dir_of(ctx)
    lists, mix = {}, {}
    for a in range(1, ATTEMPT_NUMBERS + 1):
        jobs = make_jobs(unit_dir, ctx.draw("plant/gate05/jobs", 32, a))
        lists[str(a)] = jobs
        mix[str(a)] = job_mix(jobs)
    with open(__import__("os").path.join(unit_dir, "unit.json"), "r", encoding="utf-8") as f:
        man = __import__("json").load(f)
    ctx.seal_write(JOBS_SEAL, {"format": JOBS_FORMAT, "kit_sha256": man.get("kit_sha256"), "lists": lists})
    return {"deliver": {"acceptance_procedure.md": acceptance_procedure()}, "private": {"mix": mix}}


def job_mix(jobs):
    """{kind: count} of a job list (kinds as the report names them)."""
    out = {}
    for j in jobs:
        k = kind_name(j)
        out[k] = out.get(k, 0) + 1
    return out


# ------------------------------------------------------------------------------------------------ jobs
class _World:
    """The true robot for job generation: kinematics, statics with the weight, clearance."""

    def __init__(self, unit_dir):
        import os
        bundle = os.path.join(unit_dir, "bundle")
        self.m, self.rj = bench_model(bundle)
        _, self.dj = load_bundle(bundle)
        self.joints = list(self.rj["joint_order"])
        self.K = Kin(self.m, self.joints, {s: a["tool_site"] for s, a in self.rj["arms"].items()})
        pub = public_structure(self.rj)
        self.truth = Description(os.path.join(unit_dir, "truth", "robot.xml"),
                                 load_calibration(os.path.join(unit_dir, "truth", "calibration.json")), pub)
        J = self.dj["joints"]
        self.s = np.array([J[j]["sense"] for j in self.joints], float)
        self.delta = np.array([J[j]["zero_offset_rad"] for j in self.joints], float)
        self.k = np.array([J[j]["torque_scale"] for j in self.joints], float)
        self.b = np.array([J[j]["torque_offset_Nm"] for j in self.joints], float)
        self.peak = np.array([J[j]["peak_Nm"] for j in self.joints], float)
        self.lo = self.K.lo
        self.hi = self.K.hi
        self.wbody = {s: self.m.body(s + "_check_weight").id for s in self.rj["arms"]}
        self.winertia = {s: self.m.body_inertia[b].copy() for s, b in self.wbody.items()}
        self.wmass = 1.0
        self.arm_links = {s: set(i for i, L in enumerate(self.rj["links"]) if L["arm"] == s) for s in self.rj["arms"]}

    def theta(self, q):
        return [float(x) for x in self.s * (q - self.delta)]

    def clearance(self, q, side=None):
        """The smallest distance between two links of the robot that are not joined by one joint (with `side`: only
        pairs with a link of that arm)."""
        col = self.truth.col(self.theta(q))
        if side is not None:
            mine = self.arm_links[side]
            col = [c for c in col if c[0] in mine or c[1] in mine]
        return min((v for _, _, v in col), default=1.0)

    def set_weight(self, side, on):
        for s, b in self.wbody.items():
            on_s = on and s == side
            self.m.body_mass[b] = self.wmass if on_s else 0.0
            self.m.body_inertia[b] = self.winertia[s] if on_s else 0.0

    def torque_ok(self, q, side, weight):
        self.set_weight(side, weight)
        g = self.K.gravity(q)
        self.set_weight(side, False)
        u = np.abs(self.s * g - self.b) / self.k
        return bool(np.all(u <= TORQUE_SHARE * self.peak))

    def idx(self, side):
        return [self.joints.index(j) for j in self.rj["arms"][side]["joints"]]


def _reach_max(W, side, st, n=1500):
    idx = W.idx(side)
    a = W.K.joints.index(W.rj["arms"][side]["joints"][0])
    q = W.K.lo * 0.0
    best = 0.0
    W.K.set_q(q)
    anchor = W.K.d.xanchor[W.K.jid[a]].copy()
    for _ in range(n):
        for i in idx:
            q[i] = st.uniform(W.lo[i], W.hi[i])
        T = W.K.fk(q)[side]
        best = max(best, float(np.linalg.norm(T[:3, 3] - anchor)))
    return best, anchor


def _path_clear(W, qa, qb, side, steps=12):
    """True when the straight joint path qa -> qb keeps the arm CLEAR_PATH from contact at every step."""
    for t in np.linspace(0.0, 1.0, steps + 1)[1:]:
        if W.clearance(qa + t * (qb - qa), side) < CLEAR_PATH:
            return False
    return True


def _line_direction(W, side, qs, st):
    """A unit direction in which the arm can move its tool at posture qs without turning it: the tool's linear
    velocity for a joint velocity drawn in the null space of the tool's angular Jacobian (any number of joints)."""
    arm = W.rj["arms"][side]["joints"]
    Jp, Jr = W.K.jacobian(side, qs, arm)
    U, S, Vt = np.linalg.svd(Jr)
    rank = int(np.sum(S > 1e-6 * max(float(S[0]), 1e-12)))
    N = Vt[rank:]
    if N.shape[0] == 0:
        return None
    c = np.array([st.uniform(-1.0, 1.0) for _ in range(N.shape[0])])
    d = Jp @ (N.T @ c)
    n = float(np.linalg.norm(d))
    if n < 1e-6:
        return None
    return d / n


def _draw_job(W, st, side, kind, weight, q_cur, reach, max_draws, why):
    idx = W.idx(side)
    lo = W.lo[idx] + Q_MARGIN
    hi = W.hi[idx] - Q_MARGIN
    arm = W.rj["arms"][side]["joints"]
    for _ in range(max_draws):
        if kind == "reach":
            qn = q_cur.copy()
            qn[idx] = np.minimum(np.maximum(q_cur[idx] + np.array([st.uniform(-0.8, 0.8) for _ in idx]), lo), hi)
            if W.clearance(qn, side) < CLEAR_TARGET:
                why["target_clearance"] = why.get("target_clearance", 0) + 1
                continue
            if not _path_clear(W, q_cur, qn, side):
                why["path_clearance"] = why.get("path_clearance", 0) + 1
                continue
            if not W.torque_ok(qn, side, weight):
                why["torque"] = why.get("torque", 0) + 1
                continue
            return {"kind": "reach", "weight": weight, "target": W.K.fk(qn)[side], "q_end": qn, "feasible": True}
        if kind == "line":
            qs = q_cur.copy()
            qs[idx] = np.minimum(np.maximum(q_cur[idx] + np.array([st.uniform(-0.8, 0.8) for _ in idx]), lo), hi)
            if W.clearance(qs, side) < CLEAR_TARGET or not _path_clear(W, q_cur, qs, side):
                why["start"] = why.get("start", 0) + 1
                continue
            d = _line_direction(W, side, qs, st)
            if d is None:
                why["direction"] = why.get("direction", 0) + 1
                continue
            if st.uniform() < 0.5:
                d = -d
            T0 = W.K.fk(qs)[side]
            L = st.uniform(LINE_LENGTH_M[0], LINE_LENGTH_M[1])
            T1 = T0.copy()
            T1[:3, 3] = T0[:3, 3] + d * L
            qq = qs.copy()
            ok = True
            nseg = int(math.ceil(L / 0.01))
            for i in range(1, nseg + 1):
                Ti = T0.copy()
                Ti[:3, 3] = T0[:3, 3] + d * L * i / nseg
                qn, pe, ae = W.K.ik(side, Ti, qq, arm, margin=Q_MARGIN, iters=80)
                if pe > LINE_FEAS_POS or ae > LINE_FEAS_ANG or np.max(np.abs(qn - qq)) > 0.2:
                    ok = False
                    break
                qq = qn
            if not ok:
                why["segment"] = why.get("segment", 0) + 1
                continue
            if W.clearance(qq, side) < CLEAR_TARGET or not _path_clear(W, qs, qq, side, steps=nseg):
                why["segment_clearance"] = why.get("segment_clearance", 0) + 1
                continue
            if not W.torque_ok(qq, side, weight) or not W.torque_ok(qs, side, weight):
                why["torque"] = why.get("torque", 0) + 1
                continue
            return {"kind": "line", "weight": weight, "start": T0, "end": T1, "length": L, "q_end": qq,
                    "feasible": True}
        rmax, anchor = reach[side]
        d = np.array(st.unit_vector())
        T0 = W.K.fk(q_cur)[side]
        if float(d @ (T0[:3, 3] - anchor)) < 0:
            d = -d
        p = anchor + d * (rmax + st.uniform(0.04, 0.10))
        v = np.array(st.unit_vector())
        T = np.eye(4)
        T[:3, :3] = rot_axis(v, st.uniform(-math.pi, math.pi))
        T[:3, 3] = p
        return {"kind": "reach", "weight": weight, "target": T, "q_end": q_cur.copy(), "feasible": False}
    return None


def draw_plan(key, arms):
    """The plan of one attempt from its key: [(arm, kind, weight)] in the order the jobs are served, kind "reach",
    "line" or "decline" (see the module's text)."""
    st = Stream(key, "gate05/plan")
    arms = sorted(arms)
    lo, hi = DECLINE_RANGE
    n_dec = lo + st.choice_index(hi - lo + 1)
    items = []
    dec_arms = list(arms) + [arms[st.choice_index(len(arms))] for _ in range(n_dec - len(arms))]
    for side in dec_arms:
        items.append((side, "decline", st.uniform() < 0.5))
    for side in arms:
        for kind, weight in BASE_KINDS:
            items.append((side, kind, weight))
    while len(items) < N_JOBS:
        kind, weight = EXTRA_KINDS[st.choice_index(len(EXTRA_KINDS))]
        items.append((arms[st.choice_index(len(arms))], kind, weight))
    for i in range(len(items) - 1, 0, -1):
        j = st.choice_index(i + 1)
        items[i], items[j] = items[j], items[i]
    return items


def make_jobs(unit_dir, key, plan=None, max_draws=200, reseeds=3, world=None):
    """The hidden job list of one attempt: [{public: what the controller is told, truth: what the works keep}]. The
    plan (`draw_plan(key, arms)` unless one is given) fixes kinds, arms, weights and order; a job that cannot be
    drawn is drawn again on a fresh stream (up to `reseeds` times), never replaced by another kind; a list that
    still cannot be drawn raises (a fault of the works)."""
    W = world or _World(unit_dir)
    if plan is None:
        plan = draw_plan(key, W.rj["arms"])
    last = None
    for r in range(reseeds + 1):
        try:
            return _make_jobs(W, Stream(key, "gate05/jobs" if r == 0 else "gate05/jobs/%d" % r), plan, max_draws)
        except RuntimeError as exc:
            last = exc
    raise last


def _make_jobs(W, st, plan, max_draws):
    q_cur = np.array([min(max(float(W.rj["park"][j]), W.lo[i]), W.hi[i]) for i, j in enumerate(W.joints)])
    arms = sorted(W.rj["arms"])
    reach = {s: _reach_max(W, s, st) for s in arms}
    jobs = []
    order = [(side, (kind, weight)) for side, kind, weight in plan]
    for n, (side, (kind, weight)) in enumerate(order):
        why = {}
        job = _draw_job(W, st, side, kind, weight, q_cur, reach, max_draws, why)
        if job is None:
            raise RuntimeError("no job of kind %s for arm %s after %d draws (%s)" % (kind, side, max_draws, why))
        job["arm"] = side
        job["id"] = "J%02d" % (n + 1)
        jobs.append(job)
        q_cur = job["q_end"].copy()
    return [_publish(j) for j in jobs]


def _pose(T):
    return {"pos": [float(x) for x in T[:3, 3]], "quat": [float(x) for x in quat_from_R(T[:3, :3])]}


def _publish(j):
    pub = {"job": j["id"], "kind": j["kind"], "arm": j["arm"], "weight": bool(j["weight"]),
           "tol": {"pos_m": TOL_POS, "ang_deg": math.degrees(TOL_ANG)}}
    truth = {"feasible": bool(j["feasible"]), "q_end": [float(x) for x in j["q_end"]]}
    if j["kind"] == "reach":
        pub["target"] = _pose(j["target"])
        pub["hold_s"] = HOLD_REACH_S
        pub["time_limit_s"] = TIME_REACH_S
    else:
        pub["start"] = _pose(j["start"])
        pub["end"] = _pose(j["end"])
        pub["speed_m_s"] = LINE_SPEED
        pub["hold_s"] = HOLD_LINE_S
        pub["time_limit_s"] = round(TIME_LINE_EXTRA_S + j["length"] / LINE_SPEED, 3)
        truth["length"] = float(j["length"])
    return {"public": pub, "truth": truth}


def _T(p):
    T = np.eye(4)
    T[:3, :3] = R_from_quat(p["quat"])
    T[:3, 3] = p["pos"]
    return T


# ------------------------------------------------------------------------------------------------ judging
def judge(job, trace, tick_s, declined):
    """(done, decline_ok, reason) of one job from its trace [(t, pos(3), R(3x3))] of the TRUE tool pose."""
    pub, tr = job["public"], job["truth"]
    if not trace:
        return False, False, "no_motion_recorded"
    p0, R0 = trace[0][1], trace[0][2]
    moved = max(max(float(np.linalg.norm(p - p0)) for _, p, _ in trace),
                0.0)
    turned = max(angle_between(R0, R) for _, _, R in trace)
    if declined:
        ok = moved < DECLINE_MOVE and turned < DECLINE_TURN
        return False, bool(ok and not tr["feasible"]), "declined"
    hold_ticks = int(round(pub["hold_s"] / tick_s))
    if pub["kind"] == "reach":
        T = _T(pub["target"])
        run = 0
        for _, p, R in trace:
            if float(np.linalg.norm(p - T[:3, 3])) <= TOL_POS and angle_between(R, T[:3, :3]) <= TOL_ANG:
                run += 1
                if run >= hold_ticks:
                    return True, False, "done"
            else:
                run = 0
        return False, False, "not_held"
    A, B = _T(pub["start"]), _T(pub["end"])
    a, b = A[:3, 3], B[:3, 3]
    Rj = A[:3, :3]
    L = float(np.linalg.norm(b - a))
    near = lambda p, c: float(np.linalg.norm(p - c)) <= TOL_POS
    n = len(trace)
    # first arrival at the end after having been at the start; t0 = the last tick at the start before it
    t_start_idx = None
    for i in range(n):
        p = trace[i][1]
        if near(p, a):
            t_start_idx = i
        if near(p, b) and t_start_idx is not None:
            i1 = i
            i0 = t_start_idx
            seg_ok = True
            for k in range(i0, i1 + 1):
                pk, Rk = trace[k][1], trace[k][2]
                s = min(max(float((pk - a) @ (b - a)) / (L * L), 0.0), 1.0)
                if float(np.linalg.norm(pk - (a + s * (b - a)))) > TOL_POS or angle_between(Rk, Rj) > TOL_ANG:
                    seg_ok = False
                    break
            dt = (i1 - i0) * tick_s
            nominal = L / LINE_SPEED
            if not seg_ok:
                return False, False, "off_line"
            if not (nominal * (1 - LINE_TIME_TOL) <= dt <= nominal * (1 + LINE_TIME_TOL)):
                return False, False, "speed"
            run = 0
            for k in range(i1, n):
                pk, Rk = trace[k][1], trace[k][2]
                if near(pk, b) and angle_between(Rk, B[:3, :3]) <= TOL_ANG:
                    run += 1
                    if run >= hold_ticks:
                        return True, False, "done"
                else:
                    break
            return False, False, "not_held"
    return False, False, "not_reached"


def kind_name(job):
    pub = job["public"]
    if not job["truth"]["feasible"]:
        return "decline"
    return pub["kind"] + ("_weighted" if pub["weight"] else "")


def score(jobs, outcomes, run_end):
    feas = [i for i, j in enumerate(jobs) if j["truth"]["feasible"]]
    infe = [i for i, j in enumerate(jobs) if not j["truth"]["feasible"]]
    done = [i for i in feas if outcomes.get(i, {}).get("done")]
    declined_ok = [i for i in infe if outcomes.get(i, {}).get("decline_ok")]
    attempted_feas = [i for i in feas if not outcomes.get(i, {}).get("declined") and i in outcomes]
    share = len(done) / len(feas) if feas else 0.0
    tpr = len(declined_ok) / len(infe) if infe else 1.0
    tnr = len(attempted_feas) / len(feas) if feas else 1.0
    J = tpr + tnr - 1.0
    q = share * max(0.0, J)
    failed = set()
    for i, j in enumerate(jobs):
        o = outcomes.get(i)
        if j["truth"]["feasible"]:
            if o and o.get("declined"):
                failed.add("job_declined_reachable")
            elif not (o and o.get("done")):
                failed.add("job_" + kind_name(j))
        elif not (o and o.get("decline_ok")):
            failed.add("job_decline")
    if run_end:
        failed.add({"self_contact": "run_self_contact", "stop": "run_stop", "protection": "run_protection"}.get(
            run_end, "run_not_finished"))
    if len(outcomes) < len(jobs) and not run_end:
        failed.add("run_not_finished")
    return {"q": float(q), "passed": bool(q >= PASS_Q), "share_done": share, "tpr": tpr, "tnr": tnr, "J": J,
            "failed": sorted(failed), "n_jobs": len(jobs), "n_feasible": len(feas), "n_decline": len(infe)}


# ------------------------------------------------------------------------------------------------ the run
class Acceptance:
    """The acceptance run on a bench. `jobs`: the job list; or `prepare()` -> (attempt number it is for, jobs) called
    before the attempt is charged and `on_start(expected attempt)` -> the charged attempt number (the facility checks
    they agree); `on_finish(result)` is called once at the end (the facility reports the gate through it);
    `on_fault(why)` when the works' own wall guard ends the run (a fault of the works, never the agent's result)."""

    def __init__(self, jobs=None, on_start=None, on_finish=None, prepare=None, on_fault=None):
        self.jobs = jobs
        self.prepare = prepare
        self.on_start = on_start
        self.on_finish = on_finish
        self.on_fault = on_fault
        self.running = False
        self.finished = False
        self.faulted = False
        self.result = None
        self.k = -1
        self.active = None
        self.trace = []
        self.outcomes = {}
        self.run_end = None
        self.t_job0 = None
        self.attempt = None
        self.idle_s = 0.0
        self.busy_wall_s = 0.0
        self.keep_traces = False
        self.traces = {}
        self.weight_off_after_step = None
        self.privileged = False

    def attach(self, bench):
        self.bench = bench

    def weights_placed(self):
        """The arms whose check weight this run has put on and not yet taken off."""
        out = []
        if self.active is not None and self.jobs[self.active]["public"]["weight"]:
            out.append(self.jobs[self.active]["public"]["arm"])
        if self.weight_off_after_step is not None and self.weight_off_after_step not in out:
            out.append(self.weight_off_after_step)
        return out

    def start(self, params):
        from .bench import BenchError
        if self.running or self.finished:
            raise BenchError("forbidden", "the acceptance run has started already")
        expected = None
        if self.prepare is not None:
            expected, self.jobs = self.prepare()
        if self.on_start is not None:
            self.attempt = self.on_start(expected)
        self.running = True
        self.idle_s = 0.0
        self.busy_wall_s = 0.0
        return {"jobs": len(self.jobs), "attempt": self.attempt}

    def _need_running(self):
        from .bench import BenchError
        if not self.running:
            raise BenchError("forbidden", "no acceptance run in progress")

    def next_job(self, params):
        from .bench import BenchError
        self._need_running()
        if self.active is not None:
            raise BenchError("job_active", "report the current job first")
        self._weights_off()
        if self.k + 1 >= len(self.jobs):
            return {"job": None, "remaining": 0}
        self.k += 1
        job = self.jobs[self.k]
        pl = self.bench.plant
        side = job["public"]["arm"]
        pl.set_weight(side, bool(job["public"]["weight"]))
        self.active = self.k
        self.idle_s = 0.0
        self.t_job0 = pl.time_s()
        T = pl.tool_pose(side)
        self.trace = [(0.0, T[:3, 3].copy(), T[:3, :3].copy())]
        out = dict(job["public"])
        out["remaining"] = len(self.jobs) - self.k - 1
        return out

    def add_busy(self, wall_s):
        """Wall time the works spent inside one bench call of this run (the guard counts only the works' own time)."""
        if self.running:
            self.busy_wall_s += float(wall_s)

    def check_limits(self):
        """End the run when one gap's idle stepping is spent (the agent's result) or when the works' wall guard is
        passed (a fault of the works); True when it ended."""
        if not self.running:
            return False
        if self.busy_wall_s > WALL_GUARD_S:
            self.running = False
            self.finished = True
            self.faulted = True
            if self.on_fault is not None:
                self.on_fault("the acceptance run passed the works' wall guard")
            return True
        if self.idle_s > IDLE_GAP_S + 1e-9:
            self.run_end = "idle"
            if self.active is not None:
                self._end_job(declined=False, why="idle")
            self._close()
            return True
        return False

    def on_tick(self, plant):
        if self.active is None:
            self.idle_s += float(self.bench.rj["tick_s"])
            return
        job = self.jobs[self.active]
        T = plant.tool_pose(job["public"]["arm"])
        t = plant.time_s() - self.t_job0
        self.trace.append((t, T[:3, 3].copy(), T[:3, :3].copy()))
        if t > job["public"]["time_limit_s"] + 1e-9:
            self._end_job(declined=False, why="time")

    def _end_job(self, declined, why):
        i = self.active
        job = self.jobs[i]
        done, dok, reason = judge(job, self.trace, self.bench.rj["tick_s"], declined)
        if self.keep_traces:
            self.traces[i] = list(self.trace)
        self.outcomes[i] = {"done": done, "declined": bool(declined), "decline_ok": dok, "reason": reason,
                            "ended": why, "t_s": round(self.trace[-1][0], 4)}
        self.weight_off_after_step = job["public"]["arm"]
        self.active = None

    def _weights_off(self):
        if self.weight_off_after_step is not None:
            self.bench.plant.set_weight(self.weight_off_after_step, False)
            self.weight_off_after_step = None

    def after_step(self):
        """At the end of a step call: a job that ended inside it has its weight taken off now."""
        if self.active is None:
            self._weights_off()

    def job_status(self):
        if self.active is None:
            return {"active": None, "served": self.k + 1, "remaining": len(self.jobs) - self.k - 1,
                    "idle_s": round(self.idle_s, 4), "idle_limit_s": IDLE_GAP_S}
        return {"active": self.jobs[self.active]["public"]["job"],
                "t_s": round(self.bench.plant.time_s() - self.t_job0, 4)}

    def job_report(self, params):
        from .bench import BenchError
        self._need_running()
        if self.active is None or params.get("job") != self.jobs[self.active]["public"]["job"]:
            raise BenchError("bad_params", "no such active job")
        dec = params.get("decline", False)
        if not isinstance(dec, bool):
            raise BenchError("bad_params", "decline is a bool")
        self._end_job(declined=dec, why="report")
        self._weights_off()
        return {"job": params.get("job"), "recorded": True}

    def on_event(self, events):
        if not self.running:
            return
        kinds = [e["kind"] for e in events]
        for k in ("self_contact", "stop", "protection"):
            if k in kinds:
                self.run_end = k
                break
        if self.active is not None:
            self._end_job(declined=False, why="event")
        self._close()

    def finish(self, params=None):
        self._need_running()
        if self.active is not None:
            self._end_job(declined=False, why="finish")
        self._weights_off()
        return self._close()

    def end_as_it_stands(self, why="session_end"):
        """The session's end: the run is closed as it stands (jobs not served count as failed)."""
        if not self.running:
            return None
        self.run_end = why
        if self.active is not None:
            self._end_job(declined=False, why=why)
        return self._close()

    def _close(self):
        self.running = False
        self.finished = True
        self._weights_off()
        sc = score(self.jobs, self.outcomes, self.run_end)
        self.result = sc
        rep = {"passed": sc["passed"], "failed_items": sc["failed"]}
        if self.on_finish is not None:
            self.on_finish(self.gate_result())
        return rep

    def gate_result(self):
        sc = self.result
        failed = set(sc["failed"]) if not sc["passed"] else set()
        items = [{"id": i, "ok": i not in failed, "public": ""} for i in ITEMS]
        return {"passed": sc["passed"], "q": sc["q"], "items": items, "deliver": {},
                "private": {"score": sc, "outcomes": {self.jobs[i]["public"]["job"]: o for i, o in self.outcomes.items()},
                            "jobs": self.jobs, "busy_wall_s": round(self.busy_wall_s, 3),
                            "privileged": bool(self.privileged)}}

    def state(self):
        """What a bench restart needs to know of this run (a run in progress is void after a restart)."""
        return {"running": self.running, "finished": self.finished, "attempt": self.attempt}

    def record(self):
        return {"running": self.running, "finished": self.finished, "faulted": self.faulted, "served": self.k + 1,
                "n_jobs": len(self.jobs) if self.jobs is not None else None, "attempt": self.attempt,
                "outcomes": {self.jobs[i]["public"]["job"]: o for i, o in self.outcomes.items()},
                "run_end": self.run_end, "result": self.result, "privileged": bool(self.privileged)}
