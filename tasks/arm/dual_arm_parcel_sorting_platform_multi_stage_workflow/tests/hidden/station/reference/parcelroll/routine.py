"""The reference routine at the label-facing station: quarter turns of rigid cartons by rolling them back on the
running belt with one palm (the front of the left end effector, its fingers closed), on the cell's own command path.

Both end effectors are commanded closed from the first tick (every step request carries the hands' command; the
station starts a shift with them open). The targets are written for a palm whose front lies 3.7 mm ahead of the
point they name; the tool point is moved along its axis by that less the hand's own front in the robot model, so the
fingertips stand where the targets put the palm. When the palm lets go it backs off along its own axis while it
rises, so that the pads leave the face before they move along it.

Per parcel of the shift (one at a time, as the line feeds them), from its state as it lands:
  label up                       nothing is done; the arm waits above the belt, clear of the parcel's path
  label on the downstream face   one roll back: the palm waits in front of the downstream face at the catch line,
                                 the belt runs the carton into it, the palm drives that face along an arc about the
                                 carton's upstream bottom edge until it has passed its balance, and lifts away
  label underneath               two rolls back; the catch of the second roll is speed-matched (the palm runs ahead
                                 of the face at a fraction of the belt speed and comes to rest after the contact)
  anything else, or a carton outside the reference's envelope (admission), is left alone.
A downstream carton much longer along the belt than high stands slender after its roll and would tip on over
backward when the belt picks it up: for it the right arm leaves park along a straight line in joint space checked on
the clearance model (there and back home), stands as a stop just upstream of the stance's upper part, follows the
stance from the carton's own pivot edge, backs off at once when it presses the carton or touches anything else
harder than set, lifts once the carton stands upright and still, and goes home the way it came. Otherwise the right
arm stays at park, held by the drives' own hold gains (no frame is sent for it until it is first used).
The left arm works with its upper arm raised and its forearm reaching down to the belt: it leaves park once, at the
start of the shift, along a straight line in joint space to its waiting posture (every move checked on the
clearance model against the station's structure and the other arm), and never returns to park during the shift. It is commanded every tick with one drive frame per
joint: the target posture (rate-limited along a straight line in joint space), its speed, the gravity and bias
torques of the true robot fed forward, and the softer of the two gain sets of the arm's makers. Every target posture
comes from inverse kinematics on the robot's own model, solved from the present command with a pull toward the
waiting posture; a target the arm cannot reach is not commanded.

The conveyor is the one installed (``conveyor``: the privileged state's station, read once at the start): the belt's
height, its centre line, its direction of travel and the scan line. The routine's places and moves are written in
the belt's frame U (S turned about the vertical to the travel; S itself when the conveyor stands as drawn): a
parcel's state is turned into U when it is read, a target is turned back into S when it is solved. The catch lines
and the waiting point's place along the belt are places of the robot; the waiting point stands on the installed
centre line, at a height above the installed belt.
"""

import math

import numpy as np

from .conveyor import Conveyor
from .robot import TrueRobot

# gain sets of the arm's makers for a 7-joint arm, base to tip (N m / rad, N m s / rad)
GAINS = {"soft": {"kp": (70.0, 70.0, 70.0, 60.0, 10.0, 10.0, 10.0), "kd": (2.75, 2.5, 2.0, 2.0, 0.7, 0.6, 0.5)},
         "stiff": {"kp": (230.0, 230.0, 190.0, 190.0, 30.0, 30.0, 30.0), "kd": (2.7, 2.7, 2.2, 2.2, 1.5, 1.5, 1.5)}}

DEFAULTS = dict(
    hands=(1.0, 1.0),        # the end effectors' command from the first tick on (left, right; 0 open .. 1 closed)
    face_ahead_m=0.0037,     # the targets are written for a palm whose front lies this far ahead of the point they
                             # name; the tool point is moved along its axis by this less the hand's own front (from
                             # the robot model) so that the front is where the targets put it (None: the tool point)
    catch_y=0.18,            # the catch line of a single roll (palm face, y in S)
    catch_tilt_deg=40.0,     # the palm faces upstream, tilted down by this
    low_height_m=0.14,       # a carton lower than this is caught with a palm closer to vertical (a steep palm is a
    low_catch_tilt_deg=20.0,  # ramp a low carton slides under), at a catch line the arm reaches with it
    low_catch_y=0.14,
    h_frac=0.70,             # palm height on the face, share of the carton's height
    push_in=0.010,           # the arc's target lies this far inside the face
    omega_deg_s=110.0,       # the arc's angular rate
    overshoot_deg=12.0,      # the arc runs to the balance angle plus this
    lead_deg=20.0,           # the arc's angle leads the carton's measured turn by at most this
    balance_band_deg=12.0,   # within this of the balance the arc slows to
    omega_balance_deg_s=110.0,  # this rate (the carton passes its balance slowly and falls with little spin)
    lead_balance_deg=20.0,   # and this lead
    past_balance_deg=8.0,    # the arc ends when the carton turned this far past its balance
    arc_follow=0.0,          # the arc's pivot moves downstream at this share of the belt speed
    arc_tilt_cap_deg=80.0,   # the palm turns with the face up to this tilt below the horizontal, then keeps it
    arc_t_max=3.5,           # an arc that has not brought the carton past its balance by then is given up
    rate=3.0,                # joint-space rate cap of the command (rad/s)
    first_rate=1.5,          # the same for the first move from park
    ready_p=(0.0, 0.17, 0.25),        # the waiting posture's tool point: across from the belt's centre line, along
                                      # the belt (U), above the belt's top
    ready_d=(0.0, -0.7071, -0.7071),  # and the tool's z axis there (U)
    ready_seed=(0.491, -2.625, -0.01, 1.276, 1.238, 0.402, 1.508),   # the raised-arm working posture to solve from
    release_back_m=0.03,     # the palm also backs off along its own axis by this when it lets go (the pads leave the
                             # face before they rise with it)
    release_along_m=0.02,    # and moves downstream by this
    clear_dz=0.05,           # the palm's clearance above the top of a turned carton while it rides away
    clear_past_m=0.35,       # the arm returns to its waiting posture once that carton is this far past it
    catch_y_first_of_two=0.0,   # the catch line of the first of two rolls (upstream: room for the second)
    catch_tilt_first_of_two_deg=30.0,  # and its palm tilt
    later_lead_s=0.45,       # a later roll's catch line: ahead of the face by what the belt brings in this time
    later_catch_max=0.20,    # and at most here
    later_tilt_deg=50.0,     # its palm tilt (steeper than the first catch's: more of the face below the palm)
    over_tilt_deg=60.0,      # the palm's tilt while it passes over a carton's top to get ahead of its face
    over_z_max=1.21,         # and the highest tool point it is sent to (the arm's reach above the belt)
    match_frac=0.5,          # a later roll's palm runs ahead of the face at this share of the belt speed
    match_start_m=0.05,      # once the face is this close
    match_stop_s=0.25,       # and comes to rest this long after the contact
    later_overshoot_deg=None,     # a later roll's arc runs to the balance plus this (None: overshoot_deg)
    later_past_balance_deg=None,  # and ends this far past the balance (None: past_balance_deg)
    backstop=True,           # the right arm stands behind a carton that will stand slender after its roll
    backstop_ratio=1.45,     # along-belt length / height from which a downstream carton gets the stop
    backstop_gap=0.005,      # the stop's tool point this far upstream of the stance's upstream face
    backstop_drop=0.06,      # and this far below the stance's top
    backstop_hold_s=2.0,     # the stop follows the turned carton at most this long after the release
    backstop_gains="stiff",  # the right arm's gains while it stops a carton
    backstop_range_m=0.15,   # the stop follows the stance at most this far downstream of where it was set
    backstop_force_N=120.0,  # and lifts at once when it presses the carton harder than this
    backstop_other_N=30.0,   # or touches the left arm, the base or the station with more than this
    backstop_rate=3.0,       # the right arm's joint-space rate cap
    backstop_clear_m=0.03,   # the right arm's path to its stop keeps at least this from keep-outs and the left arm
    right_seed=(-0.491, 2.625, 0.01, 1.276, -1.238, -0.402, -1.508),
    gains="soft",
    arc_gains="soft",
    guard="enforce",         # the clearance check of every move of both arms: enforce | measure (count only) | off
    guard_box_m=0.015,       # every move keeps this from the station's keep-out boxes (or does not come closer)
    guard_arm_m=0.03,        # and this from the other arm where it really is and where it is sent
    w_null=0.05,             # the pull toward the waiting posture in the null space of the tool task
    ik_hold_m=0.03,          # a target farther than this from the arm's reach is not commanded
    # admission: what the reference attempts (False: every carton a roll back can turn, for evidence runs only)
    admission=True,
    label_positions=("downstream", "underneath"),
    kinds=("rigid",),
    height_m=(0.105, 0.185),
    along_m=(0.135, 0.31),
    across_m=(0.135, 0.31),
    mass_kg=(0.0, 2.05),
    belt_m_s=(0.12, 0.33),
    yaw_tol_deg=10.0,
    indexing=False,
    near_com_ratio=0.25,     # a downstream carton whose stance after the roll has its centre of mass toward the robot
                             # (smaller x) by this share of the stance's half width across the belt is left alone
    guard_hold_s=0.5,        # a right-arm target that the clearance check holds back this long is given up (next one)
)


def _rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _quat_mat(q):
    w, x, y, z = (float(v) for v in q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _tilted(tilt_deg):
    t = math.radians(tilt_deg)
    return np.array([0.0, -math.cos(t), -math.sin(t)])


class ShiftDone(Exception):
    """The shift is over."""


class ParcelU:
    """A parcel's state (the cell's own record of it) with its place, its rotation and its label's normal in the
    belt's frame U; every other field is the record's."""

    __slots__ = ("_ps", "pos", "R", "label_normal")

    def __init__(self, ps, conveyor):
        self._ps = ps
        self.pos = conveyor.to_u(ps.pos)
        self.R = conveyor.rot_to_u(_quat_mat(ps.quat))
        self.label_normal = conveyor.to_u(ps.label_normal)

    def __getattr__(self, name):
        return getattr(self._ps, name)


class Sorter:
    """The reference program of one shift (``run``)."""

    def __init__(self, server, options=None):
        self.srv = server
        self.w = server.world
        self.o = dict(DEFAULTS)
        self.o.update(options or {})
        self.hands = [float(min(1.0, max(0.0, float(v)))) for v in self.o["hands"]]
        self.r = TrueRobot(server)
        self.arm = "left"
        self.n = len(self.r.joints[self.arm])
        self.cv = Conveyor.of(server)                 # the conveyor as installed (the privileged state's station)
        self.belt_z = self.cv.top_z                   # the belt's top (z is the same in U and S)
        self.x_c = self.cv.x_c                        # the belt's centre line (U)
        self.q_cmd = self.r.q(self.arm)
        self.log = []
        self.parcels = {}
        self.stats = {"ik_fail": 0, "ticks": 0, "declined": 0, "attempted": 0, "rolls": 0,
                      "first_move_clearance_m": None, "right_targets_given_up": 0}
        self.q2_held = 0
        self._multi_last = -10
        self._gains = {}
        for name, g in GAINS.items():
            if self.n == 7:
                self._gains[name] = (np.array(g["kp"]), np.array(g["kd"]))
            else:                                    # an arm of another joint count: gains in proportion to the peak
                pk = self.r.peak[self.arm]
                f = 1.0 if name == "soft" else 3.0
                self._gains[name] = (f * 2.0 * pk, 0.07 * pk)
        self.gain_name = self.o["gains"]
        self.trace = [] if self.o.get("trace") else None
        # the point the targets are written for: the tool point moved back along the tool axis by how far the hand's
        # own front lies ahead of it, less face_ahead_m (none when face_ahead_m is None)
        self.face_now = self.r.face_ahead(self.arm)
        self.face_shift = 0.0 if self.o["face_ahead_m"] is None else float(self.o["face_ahead_m"]) - self.face_now
        seed = np.asarray(self.o["ready_seed"], float)
        if seed.shape != (self.n,):
            seed = self.r.park[self.arm].copy()
        rp = self.o["ready_p"]
        self.ready_point = np.array([self.x_c + float(rp[0]), float(rp[1]), self.belt_z + float(rp[2])])
        p_s, d_s = self._tool_target(self.ready_point, self.o["ready_d"])
        self.q_ready, pe, ae = self.r.ik(self.arm, p_s, d_s, seed, iters=120, q_nom=seed, w_null=0.1)
        self.q_nom = self.q_ready.copy()
        self.ready_ok = pe < 0.005 and ae < math.radians(3)
        self.q2_cmd = self.r.q("right")
        self.q2_target = None
        self.q2_active = False
        self.q2_ready = self.r.park["right"].copy()
        self.q2_queue = []
        self.q2_place = None
        self.clear = None
        self.backstop_info = None
        self.guard = None
        if self.o["backstop"] or self.o["guard"] != "off":
            from .robot import Clearance
            self.clear = Clearance(self.r)
        if self.o["guard"] != "off":
            from .robot import MoveGuard
            self.guard = MoveGuard(self.clear, margin_box=self.o["guard_box_m"], margin_arm=self.o["guard_arm_m"])

    # ------------------------------------------------------------------ the world
    @property
    def t(self):
        return float(self.w.time)

    def done(self):
        return bool(self.w.done)

    def station_slot(self):
        """The slot of the parcel in the station (the line feeds one at a time), or None."""
        if self.w.setting:
            return self.w._station_parcel()
        best = None
        for i, s in enumerate(self.w.slots):
            if s.active:
                ps = self.w.truth.parcel_state(i)
                along = float(self.cv.to_u(ps.pos)[1])
                if self.cv.upstream_of_scan(ps.pos) and (best is None or along > best[1]):
                    best = (i, along)
        return None if best is None else best[0]

    def pstate(self, slot):
        """The parcel's state in U (``ParcelU``), or None when its slot is not on the line."""
        return ParcelU(self.w.truth.parcel_state(slot), self.cv) if self.w.slots[slot].active else None

    @staticmethod
    def extent(ps):
        """Half extents of the parcel along U's axes (across, along, up: its box turned by its pose)."""
        R = np.abs(ps.R)
        return R @ (np.asarray(ps.size, float) / 2.0)

    @staticmethod
    def label_place(ps):
        n = np.asarray(ps.label_normal, float)
        if n[2] > 0.5:
            return "top"
        if n[2] < -0.5:
            return "underneath"
        if abs(n[1]) >= abs(n[0]):
            return "downstream" if n[1] > 0 else "upstream"
        return "far_side" if n[0] > 0 else "near_side"

    def belt_speed(self):
        return float(self.w.shift.speed_at(self.t))

    # ------------------------------------------------------------------ commands
    def tick(self, q_star=None, rate=None, gains=None):
        """One 20 ms tick: the left arm's command moves toward q_star (None: holds) at the rate cap, with its speed,
        the true robot's gravity and bias torques fed forward and the gains of `gains`."""
        if self.done():
            raise ShiftDone()
        r = self.o["rate"] if rate is None else rate
        dq = np.zeros(self.n) if q_star is None else (np.asarray(q_star, float) - self.q_cmd)
        m = float(np.max(np.abs(dq)))
        if m > r * 0.02:
            dq *= r * 0.02 / m
        g = self.guard
        if g is not None and m > 0.0:
            ok = g.allow(self.arm, self.q_cmd, self.q_cmd + dq, (self.r.q("right"), self.q2_cmd))
            if not ok and self.o["guard"] == "enforce":
                dq = np.zeros(self.n)
        self.q_cmd = self.q_cmd + dq
        kp, kd = self._gains[gains or self.gain_name]
        frames = {self.arm: self.r.frame(self.arm, self.q_cmd, dq / 0.02, self.r.bias(self.arm), kp, kd)}
        if self.q2_active and self.q2_target is not None:
            if self.q2_queue and float(np.max(np.abs(self.q2_target - self.q2_cmd))) < 1e-3:
                self.q2_target = self.q2_queue.pop(0)
            dq2 = np.asarray(self.q2_target, float) - self.q2_cmd
            m2 = float(np.max(np.abs(dq2)))
            if m2 > self.o["backstop_rate"] * 0.02:
                dq2 *= self.o["backstop_rate"] * 0.02 / m2
            if g is not None and m2 > 0.0:
                ok = g.allow("right", self.q2_cmd, self.q2_cmd + dq2, (self.r.q(self.arm), self.q_cmd))
                if not ok and self.o["guard"] == "enforce":
                    dq2 = np.zeros_like(dq2)
                    self.q2_held += 1
                    if self.q2_held * 0.02 >= self.o["guard_hold_s"]:      # give the target up: the next one
                        self.q2_held = 0
                        self.q2_target = self.q2_queue.pop(0) if self.q2_queue else self.q2_cmd.copy()
                        self.stats["right_targets_given_up"] += 1
                else:
                    self.q2_held = 0
            self.q2_cmd = self.q2_cmd + dq2
            kp2, kd2 = self._gains[self.o["backstop_gains"] if getattr(self, "backstop_info", None) else self.gain_name]
            frames["right"] = self.r.frame("right", self.q2_cmd, dq2 / 0.02, self.r.bias("right"), kp2, kd2)
        out = self.srv.handle("step", {"frames": frames, "ee": list(self.hands), "n": 1})
        self.stats["ticks"] += 1
        if isinstance(out, dict) and out.get("error"):
            raise ShiftDone()
        if self.done():
            raise ShiftDone()
        return out

    def _tool_target(self, p, d):
        """(tool point, tool axis) in S that put the targets' point at p with the tool's z axis along d (both U)."""
        dn = np.asarray(d, float) / max(1e-12, float(np.linalg.norm(d)))
        return self.cv.to_s(np.asarray(p, float) + self.face_shift * dn), self.cv.to_s(d)

    def solve(self, p, d):
        """A posture with the targets' point at p and the tool's z axis along d (U), from the present command (local
        solve; a solve from seeds near the command when the local one fails, at most every five ticks). None when out
        of reach."""
        o = self.o
        p, d = self._tool_target(p, d)
        q, pe, ae = self.r.ik(self.arm, p, d, self.q_cmd, iters=14, q_nom=self.q_nom, w_null=o["w_null"])
        if (pe > 0.006 or ae > math.radians(4)) and self.stats["ticks"] - self._multi_last >= 5:
            self._multi_last = self.stats["ticks"]
            rng = np.random.default_rng(self.stats["ticks"])
            lo, hi = self.r.lo[self.arm], self.r.hi[self.arm]
            best = (pe + 0.1 * ae + 1.0, q, pe, ae)
            for k in range(6):
                base = self.q_cmd if k % 2 == 0 else self.q_nom
                q0 = np.clip(base + rng.normal(0.0, 0.25, self.n), lo, hi)
                q2, pe2, ae2 = self.r.ik(self.arm, p, d, q0, iters=40, q_nom=self.q_nom, w_null=o["w_null"])
                score = pe2 + 0.1 * ae2 + 0.02 * float(np.abs(q2 - self.q_cmd).sum())
                if pe2 < 0.003 and ae2 < math.radians(3) and score < best[0]:
                    best = (score, q2, pe2, ae2)
            _, q, pe, ae = best
        if pe > 0.02:
            self.stats["ik_fail"] += 1
        if pe > o["ik_hold_m"]:
            return None
        return q

    def step_to(self, p, d, rate=None, gains=None):
        q = self.solve(p, d)
        if self.trace is not None:
            tip, ax = self.tip()
            dn = np.asarray(d, float) / np.linalg.norm(d)
            self.trace.append((round(self.t, 2), self.log[-1][1] if self.log else "", [round(float(v), 3) for v in p],
                               [round(float(v), 3) for v in tip], q is not None,
                               round(math.degrees(math.acos(float(np.clip(ax @ dn, -1, 1)))), 1)))
        return self.tick(q, rate=rate, gains=gains)

    def tip(self):
        """The targets' point and the tool's z axis at the arm's true posture (U)."""
        p, R = self.r.fk(self.arm, self.r.q(self.arm))
        return self.cv.to_u(p - self.face_shift * R[:, 2]), self.cv.to_u(R[:, 2])

    def phase(self, name, **kw):
        self.log.append([round(self.t, 2), name] + ([kw] if kw else []))

    # ------------------------------------------------------------------ admission
    def admit(self, ps, info):
        """(admitted, reason): whether the reference attempts this parcel (the parcel as it landed)."""
        o = self.o
        if info["place"] == "top":
            return False, "label_up"
        if not o["admission"]:
            # evidence runs only: every carton whose label a roll back can bring up is attempted, whatever it is
            return (info["place"] in ("downstream", "underneath", "upstream")), "no_admission"
        if info["place"] not in o["label_positions"]:
            return False, "label_position"
        if ps.kind not in o["kinds"]:
            return False, "kind"
        if bool((self.w.setting or {}).get("indexing")) and not o["indexing"]:
            return False, "indexing"
        if not self.ready_ok:
            return False, "no_waiting_posture"
        v = self.belt_speed()
        if not (o["belt_m_s"][0] <= v <= o["belt_m_s"][1]):
            return False, "belt_speed"
        L, W, H = info["along"], info["across"], info["height"]
        for val, key in ((H, "height_m"), (L, "along_m"), (W, "across_m"), (info["mass"], "mass_kg")):
            if not (o[key][0] <= val <= o[key][1]):
                return False, key
        if info["yaw_off_deg"] > o["yaw_tol_deg"]:
            return False, "yaw"
        if info["place"] == "downstream" and info["com_near_ratio"] >= o["near_com_ratio"]:
            return False, "stance_com_near_side"
        return True, "ok"

    @staticmethod
    def sides(ps):
        """The parcel's box sides nearest to U's axes (across, along, height) and the box axes they belong to."""
        R = np.abs(ps.R)
        size = np.asarray(ps.size, float)
        ax = [int(np.argmax(R[i, :])) for i in range(3)]
        return size[ax[0]], size[ax[1]], size[ax[2]], ax

    def landing_info(self, slot, ps):
        p = self.w.slots[slot].parcel
        R = ps.R
        yaw = math.atan2(R[1, 0], R[0, 0])           # the parcel's heading against the conveyor's
        off = abs(((yaw + math.pi / 4) % (math.pi / 2)) - math.pi / 4)
        W, L, H, _ = self.sides(ps)
        c = R @ np.asarray(p.com_offset, float)      # the true centre of mass offset in U; a roll about the across
        near = max(0.0, -float(c[0])) / max(float(W) / 2.0, 1e-6)   # axis keeps it: toward the robot is -x
        return {"place": self.label_place(ps), "along": float(L), "across": float(W), "height": float(H),
                "mass": float(p.mass), "yaw_off_deg": math.degrees(off), "kind": ps.kind,
                "com_near_ratio": near}

    def balance_angle(self, slot, ps):
        """The turn about the upstream bottom edge at which the carton's centre of mass (its true offset included)
        stands over that edge."""
        R = ps.R
        c = R @ np.asarray(self.w.slots[slot].parcel.com_offset, float)
        ext = self.extent(ps)
        return math.atan2(ext[1] + float(c[1]), ext[2] + float(c[2]))

    # ------------------------------------------------------------------ the shift
    def run(self):
        seen = set()
        try:
            self.first_move()
            while True:
                k = self.station_slot()
                if k is None or k in seen:
                    self.wait()
                    continue
                ps = self.pstate(k)
                if ps is None or not ps.on_belt:
                    self.wait()
                    continue
                seen.add(k)
                info = self.landing_info(k, ps)
                ok, why = self.admit(ps, info)
                rec = {"slot": k, "place": info["place"], "admitted": ok, "why": why, "t": round(self.t, 2),
                       "size": [round(v, 3) for v in (info["across"], info["along"], info["height"])]}
                self.parcels[k] = rec
                if not ok:
                    if why != "label_up":
                        self.stats["declined"] += 1
                    continue
                self.stats["attempted"] += 1
                rolls = {"downstream": 1, "underneath": 2, "upstream": 3}[info["place"]]
                if rolls != 1:
                    self.backstop_home()
                rec["backstop"] = self.place_backstop(info) if rolls == 1 else False
                done = 0
                for i in range(rolls):
                    ok_roll = self.roll_back(k, later=(i > 0), first_of_two=(rolls == 2 and i == 0))
                    if ok_roll:
                        done += 1
                    if not ok_roll and i == 0:
                        break
                rec["rolls_done"] = done
                self.clear_up(k)
        except ShiftDone:
            pass
        return {"summary": {"parcels": len(self.parcels), "attempted": self.stats["attempted"],
                            "declined": self.stats["declined"], "rolls": self.stats["rolls"],
                            "ik_fail": self.stats["ik_fail"], "ticks": self.stats["ticks"],
                            "ready_ok": bool(self.ready_ok), "hands": list(self.hands),
                            "face_ahead_m": round(float(self.face_now), 5), "face_shift_m": round(self.face_shift, 5),
                            "keep_outs": None if self.clear is None else list(self.clear.box_names),
                            "conveyor": self.cv.summary(),
                            "guard": None if self.guard is None else dict(self.guard.stats),
                            "right_targets_given_up": self.stats["right_targets_given_up"]},
                "parcels": list(self.parcels.values()), "log": self.log[-600:], "trace": self.trace}

    def place_backstop(self, info):
        """The right arm's stop behind a carton that will stand slender after its roll back: its tool point upstream
        of the stance's upstream face and below its top, tool axis down, reached from park along a straight line in
        joint space that keeps clear of the station's keep-outs, the riser, the rails and the left arm (checked on
        the clearance model before it is commanded). Returns whether a stop was set."""
        o = self.o
        if not o["backstop"] or self.clear is None:
            return False
        L, H = info["along"], info["height"]
        if L / max(H, 1e-6) < o["backstop_ratio"]:
            return False
        low = H < o["low_height_m"]
        catch_y = o["low_catch_y"] if low else o["catch_y"]
        p = np.array([self.x_c, catch_y - L - H - o["backstop_gap"], self.belt_z + L - o["backstop_drop"]])
        seed = np.asarray(o["right_seed"], float)
        if seed.shape != self.q2_cmd.shape:
            return False
        q, pe, ae = self.r.ik("right", self.cv.to_s(p), (0.0, 0.0, -1.0), seed, iters=80, q_nom=seed, w_null=0.05)
        if pe > 0.008 or ae > math.radians(4):
            self.phase("backstop", set=False, why="reach")
            return False
        worst = 9.0
        # the left arm where it really is, where it is sent and where it waits (the stop is set while it may be at any)
        left_pts = np.vstack([self.clear.points("left", q_l) for q_l in (self.q_ready, self.q_cmd, self.r.q(self.arm))])
        from scipy.spatial import cKDTree
        tree = cKDTree(left_pts)
        starts = [self.q2_cmd] + ([self.q2_ready] if float(np.max(np.abs(self.q2_cmd - self.q2_ready))) > 1e-3 else [])
        for q_from in starts:                  # the way there, and the way home (to park) the stop will take
            for s_ in np.linspace(0.0, 1.0, 16):
                W = self.clear.points("right", q_from + s_ * (q - q_from), other=self.q_ready)
                worst = min(worst, min(self.clear.box_distance(W).values()), float(tree.query(W)[0].min()))
        if worst < o["backstop_clear_m"]:
            self.phase("backstop", set=False, why="clearance", m=round(worst, 3))
            return False
        self.q2_target = q
        self.q2_queue = []
        self.q2_place = q.copy()
        self.q2_active = True
        self.backstop_info = dict(info)
        self.backstop_info["y_place"] = float(p[1])
        self.phase("backstop", set=True, m=round(worst, 3))
        return True

    def retarget_backstop(self, pivot_y, x):
        """The stop moved to the stance the carton will take from the pivot edge measured at the start of the arc
        (a small move of the right arm from its pre-set stop)."""
        info = getattr(self, "backstop_info", None)
        if not info or not self.q2_active:
            return
        o = self.o
        p = np.array([x, pivot_y - info["height"] - o["backstop_gap"], self.belt_z + info["along"] - o["backstop_drop"]])
        q, pe, ae = self.r.ik("right", self.cv.to_s(p), (0.0, 0.0, -1.0), self.q2_target, iters=40,
                              q_nom=self.q2_target, w_null=0.02)
        if pe < 0.008 and ae < math.radians(4) and float(np.max(np.abs(q - self.q2_target))) < 0.6:
            self.q2_target = q
            self.phase("backstop_retarget", y=round(float(p[1]), 3))

    @staticmethod
    def _corners(ps):
        R = ps.R
        h = np.asarray(ps.size, float) / 2.0
        C = np.array([[a, b, c] for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)], float) * h
        return C, C @ R.T + np.asarray(ps.pos, float)

    def mark_pivot(self, slot):
        """Remembers which corners of the carton form the edge it rolls about (the upstream bottom edge now)."""
        ps = self.pstate(slot)
        if ps is None or not getattr(self, "backstop_info", None):
            return
        C, W = self._corners(ps)
        low = np.argsort(W[:, 2])[:4]
        edge = low[np.argsort(W[low, 1])[:2]]
        self.backstop_info["edge"] = C[edge]

    def track_backstop(self, slot):
        """While the carton rolls and settles: the stop follows the upstream face of the stance the carton takes, from
        the edge it rolls about (its downstream bottom edge after the roll) and its depth (every third tick)."""
        info = getattr(self, "backstop_info", None)
        if not info or not self.q2_active or info.get("edge") is None:
            return
        on_carton, other = self.stop_force(slot)
        if on_carton > self.o["backstop_force_N"] or other > self.o["backstop_other_N"]:
            self.phase("backstop_backs_off", carton=round(on_carton, 1), other=round(other, 1))
            self.lift_backstop()
            return
        if self.stats["ticks"] % 3:
            return
        ps = self.pstate(slot)
        if ps is None:
            return
        R = ps.R
        edge = info["edge"] @ R.T + np.asarray(ps.pos, float)
        pivot_y = float(np.mean(edge[:, 1]))
        o = self.o
        p = np.array([float(ps.pos[0]), pivot_y - info["height"] - o["backstop_gap"],
                      self.belt_z + info["along"] - o["backstop_drop"]])
        if p[1] > info["y_place"] + o["backstop_range_m"]:
            self.lift_backstop()
            return
        q, pe, ae = self.r.ik("right", self.cv.to_s(p), (0.0, 0.0, -1.0), self.q2_target, iters=10,
                              q_nom=self.q2_target, w_null=0.02)
        if pe < 0.01 and ae < math.radians(5) and float(np.max(np.abs(q - self.q2_target))) < 0.5:
            self.q2_target = q

    def stop_force(self, slot):
        """(carton, other): the summed normal forces of the right arm's contacts on the carton and on anything else
        that is not a parcel (the left arm, the base, station structure) now (the cell's true contacts)."""
        import mujoco
        w = self.w
        m, d = w.model, w.data
        side = w.binding.side_of_body
        f6 = np.zeros(6)
        on_carton = other = 0.0
        for k in range(d.ncon):
            c = d.contact[k]
            g1, g2 = int(c.geom[0]), int(c.geom[1])
            for a, b in ((g1, g2), (g2, g1)):
                if not (w._geom_is_robot[a] and side[int(m.geom_bodyid[a])] == 2) or c.efc_address < 0:
                    continue
                if w._geom_is_robot[b] and side[int(m.geom_bodyid[b])] == 2:
                    continue
                mujoco.mj_contactForce(m, d, k, f6)
                if w.parcel_geom_slot[b] == slot:
                    on_carton += abs(float(f6[0]))
                elif w.parcel_geom_slot[b] < 0:
                    other += abs(float(f6[0]))
        return on_carton, other

    def lift_backstop(self):
        """The stop rises 0.10 m above where it is, then goes home (park) once the carton has ridden on."""
        if not self.q2_active or not getattr(self, "backstop_info", None):
            return
        p, R = self.r.fk("right", self.q2_cmd)
        q, pe, ae = self.r.ik("right", p + np.array([0.0, 0.0, 0.10]), R[:, 2], self.q2_cmd, iters=30,
                              q_nom=self.q2_cmd, w_null=0.02)
        self.q2_target = q if pe < 0.02 else self.q2_cmd.copy()
        # home along the checked way: back to the posture the stop was first set at, then to park
        self.q2_queue = [x for x in (self.q2_place, self.q2_ready) if x is not None]
        self.backstop_info = None
        self.phase("backstop_lift")

    def backstop_home(self):
        if self.q2_active and getattr(self, "backstop_info", None):
            self.lift_backstop()
        elif self.q2_active and not self.q2_queue:
            self.q2_target = self.q2_ready
        self.backstop_info = None

    def first_move(self):
        """From park to the waiting posture along a straight line in joint space."""
        self.phase("first_move")
        while float(np.max(np.abs(self.q_cmd - self.q_ready))) > 1e-4:
            self.tick(self.q_ready, rate=self.o["first_rate"])
        t0 = self.t
        while self.t - t0 < 0.3:
            self.tick(self.q_ready)

    def wait(self):
        self.tick(self.q_ready)

    # ------------------------------------------------------------------ the roll back
    def roll_back(self, slot, later=False, first_of_two=False):
        o = self.o
        ps = self.pstate(slot)
        if ps is None:
            return False
        ext = self.extent(ps)
        H = 2 * ext[2]
        h = o["h_frac"] * H
        x_c = float(ps.pos[0])
        v_b = self.belt_speed()
        if later:
            # ahead of where the face will be once the palm can be in front of it, within the arm's reach
            y_face = float(ps.pos[1] + ext[1])
            catch_y = min(y_face + v_b * o["later_lead_s"] + 0.05, o["later_catch_max"])
            d_catch = _tilted(o["later_tilt_deg"])
        else:
            low = H < o["low_height_m"]
            if first_of_two:
                catch_y = o["catch_y_first_of_two"]
                tilt = o["low_catch_tilt_deg"] if low else o["catch_tilt_first_of_two_deg"]
            else:
                catch_y = o["low_catch_y"] if low else o["catch_y"]
                tilt = o["low_catch_tilt_deg"] if low else o["catch_tilt_deg"]
            d_catch = _tilted(tilt)
        # approach: over the carton's top while the palm is not yet ahead of its face, then down in front of it
        self.phase("approach", later=later, y=round(catch_y, 3))
        ta = self.t
        y_max = o["later_catch_max"] if later else catch_y + 0.05
        while self.t - ta < 2.0:
            ps = self.pstate(slot)
            if ps is None:
                return False
            ext = self.extent(ps)
            top = float(ps.pos[2] + ext[2])
            y_face = float(ps.pos[1] + ext[1])
            tip, _ = self.tip()
            ahead = tip[1] > y_face + 0.03
            if later and y_face + 0.03 > y_max:
                self.phase("too_late")
                return False
            if ahead:
                catch_y = max(catch_y, y_face + 0.04) if later else catch_y
                pa = np.array([x_c, min(catch_y + 0.02, y_max), self.belt_z + h])
                d = d_catch
            else:
                if later:
                    top = min(top, self.belt_z + getattr(self, "next_height", 2 * ext[2]))
                pa = np.array([x_c, min(y_face + 0.07, y_max),
                               min(max(top + 0.03, self.belt_z + h + 0.04), o["over_z_max"])])
                d = _tilted(o["over_tilt_deg"]) if later else d_catch
            self.step_to(pa, d, rate=(4.0 if later else None))
            if ahead and float(np.linalg.norm(tip - pa)) < 0.015:
                break
            if y_face > catch_y - 0.01:
                break
        # wait in front of the face; a later roll runs ahead of the face and comes to rest after the contact
        self.phase("catch_wait", y=round(catch_y, 3))
        t0 = self.t
        y_p = catch_y
        t_contact = None
        while self.t - t0 < 30.0:
            ps = self.pstate(slot)
            if ps is None:
                return False
            ext = self.extent(ps)
            y_face = float(ps.pos[1] + ext[1])
            if later:
                if t_contact is None and (ps.touching_robot or y_face >= y_p - 0.004):
                    t_contact = self.t
                if t_contact is None:
                    if y_face > y_p - o["match_start_m"]:
                        y_p += o["match_frac"] * v_b * 0.02
                else:
                    s = max(0.0, 1.0 - (self.t - t_contact) / o["match_stop_s"])
                    y_p += o["match_frac"] * v_b * 0.02 * s
                    if s <= 0.0:
                        break
            else:
                if y_face >= y_p - 0.006:
                    break
            p = np.array([x_c, y_p, self.belt_z + h])
            self.step_to(p, d_catch)
        # the arc about the upstream bottom edge
        ps = self.pstate(slot)
        if ps is None:
            return False
        ext = self.extent(ps)
        L, H = 2 * ext[1], 2 * ext[2]
        pivot = np.array([x_c, float(ps.pos[1] - ext[1]), self.belt_z])
        r0 = np.array([0.0, L, h])
        if not later and not first_of_two:
            self.mark_pivot(slot)
            self.retarget_backstop(float(pivot[1]), float(ps.pos[0]))
        ok = self.arc(slot, pivot, r0, d_catch, self.balance_angle(slot, ps), later=later)
        if not ok and getattr(self, "backstop_info", None):
            self.lift_backstop()
        self.next_height = float(L) if ok else float(H)
        # let go: up (to clear the top the carton will have once it has fallen) and a little downstream
        self.phase("release", ok=ok)
        p_tip, d_tip = self.tip()
        z_clear = min(max(float(p_tip[2]), self.belt_z + self.next_height + o["clear_dz"]), o["over_z_max"])
        lift = max(0.0, z_clear - float(p_tip[2])) if first_of_two else 0.10
        back = (-np.asarray(d_tip, float) * o["release_back_m"]) if o["release_back_m"] > 0 else np.zeros(3)
        t2 = self.t
        while self.t - t2 < 0.35:
            s = min(1.0, (self.t - t2) / 0.25)
            self.track_backstop(slot)
            self.step_to(p_tip + back * s + np.array([0.0, o["release_along_m"] * s, lift * s]), d_tip, rate=4.0)
        self.stats["rolls"] += 1
        return ok

    def turn_angle(self, slot, R0, v0):
        ps = self.pstate(slot)
        if ps is None:
            return 0.0
        Rn = ps.R
        v1 = (Rn @ R0.T) @ v0
        return math.atan2(float(np.cross(v0, v1)[0]), float(v0 @ v1))

    def arc(self, slot, pivot, r0, n_app, theta_b, later=False):
        """The palm along an arc about the pivot edge: target = pivot + rot(th) r0 + push_in rot(th) n_app, th
        ramping to the balance angle plus the overshoot, never more than lead_deg ahead of the carton's turn; ends
        when the carton has turned past its balance (a later roll: its own overshoot and end when they are set)."""
        o = self.o
        over = o["later_overshoot_deg"] if later and o["later_overshoot_deg"] is not None else o["overshoot_deg"]
        past = o["later_past_balance_deg"] if later and o["later_past_balance_deg"] is not None \
            else o["past_balance_deg"]
        theta_end = theta_b + math.radians(over)
        omega = math.radians(o["omega_deg_s"])
        lead = math.radians(o["lead_deg"])
        ps = self.pstate(slot)
        R_start = ps.R
        v0 = np.array([0.0, 1.0, 0.0])
        self.phase("arc", theta_b=round(math.degrees(theta_b), 1))
        t1 = self.t
        v_b = self.belt_speed()
        th = 0.0
        turned = 0.0
        while self.t - t1 < o["arc_t_max"]:
            if self.pstate(slot) is None:
                return False
            turned = abs(self.turn_angle(slot, R_start, v0))
            near = th >= theta_b - math.radians(o["balance_band_deg"])
            w_now = math.radians(o["omega_balance_deg_s"]) if near else omega
            ld = math.radians(o["lead_balance_deg"]) if near else lead
            th = min(theta_end, th + w_now * 0.02, turned + ld)
            Rm = _rot_x(th)
            nrm = Rm @ n_app
            piv = pivot + np.array([0.0, o["arc_follow"] * v_b * (self.t - t1), 0.0])
            p = piv + Rm @ r0 + o["push_in"] * nrm
            tilt = math.degrees(math.atan2(-nrm[2], -nrm[1]))
            d = nrm if tilt <= o["arc_tilt_cap_deg"] else _tilted(o["arc_tilt_cap_deg"])
            self.track_backstop(slot)
            self.step_to(p, d, gains=o["arc_gains"])
            turned = abs(self.turn_angle(slot, R_start, v0))
            ps = self.pstate(slot)
            if ps is None:
                return False
            tip, _ = self.tip()
            if turned < math.radians(10.0) and float(ps.pos[1] - self.extent(ps)[1]) > tip[1] - 0.02:
                self.phase("slipped_under")
                return False
            if turned > theta_b + math.radians(past):
                break
        return turned > theta_b

    def clear_up(self, slot):
        """After the last roll: the palm stays above the turned carton (rising when its top is near) while the carton
        rides on under it, and returns to the waiting posture only once the carton is past that posture."""
        self.phase("clear_up")
        p0, d0 = self.tip()
        t0 = self.t
        upright_t = None
        y_ready = float(self.o["ready_p"][1])
        while self.t - t0 < 20.0:
            ps = self.pstate(slot)
            if ps is None:
                break
            ext = self.extent(ps)
            y_up = float(ps.pos[1] - ext[1])
            top = float(ps.pos[2] + ext[2])
            if y_up > y_ready + self.o["clear_past_m"]:
                break
            p = np.array([p0[0], p0[1], max(float(p0[2]), top + self.o["clear_dz"])])
            if getattr(self, "backstop_info", None):
                upright = math.degrees(ps.label_angle) < 8.0 and float(np.linalg.norm(ps.angvel)) < 0.3
                upright_t = (upright_t if upright_t is not None else self.t) if upright else None
                if self.t - t0 < self.o["backstop_hold_s"] and (upright_t is None or self.t - upright_t < 0.3):
                    self.track_backstop(slot)
                else:
                    self.lift_backstop()
            self.step_to(p, d0, rate=3.0)
        self.phase("to_ready")
        self.backstop_home()
        while float(np.max(np.abs(self.q_cmd - self.q_ready))) > 1e-3:
            self.tick(self.q_ready)
