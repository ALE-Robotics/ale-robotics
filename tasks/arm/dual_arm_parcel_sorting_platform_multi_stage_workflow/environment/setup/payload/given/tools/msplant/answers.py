"""A robot description's answers at given module readings: tool poses, static drive figures, self-contacts.

`Description(model_path, calibration, public)` compiles a description (an MJCF file plus its calibration) and checks
it against the published contract `public` (see `public_structure`): the link-level contract, numbers that are finite
(and not negative where the quantity cannot be), the drive limits. `answers(readings)` evaluates it:

  readings = {"kin": [[theta per joint]], "grav": [[...]], "col": [[...]]}, theta in each module's own sense and
             zero, joints in public["joints"] order
  answers  = {"kin":  [{arm: [x, y, z, r11 .. r33]}] the tool sites' poses in R,
              "grav": [[u per joint]] the drive figure that holds the posture statically: the actuator's
                      tau = gear (gain u + bias) solved for u with tau the static gravity torque,
              "col":  [[[link a, link b, distance]]] the closest distance of every pair of links (by index in
                      public["links"]) that are not joined by one joint, for pairs closer than CONTACT_MARGIN
                      (negative = penetration),
              "probe": [[distance per point]] for readings "probe": [{"points": [[link, x, y, z]]}]: the signed
                      distance of each point to the collision pieces of the link it names (by index in
                      public["links"]), the point given in THAT LINK'S OWN FRAME: the frame of the description's body
                      that carries the link's name. A link's collision geoms are fixed in that frame (its other bodies
                      carry no joint), so the distance is the same at every posture: no reading and no calibration
                      enters it. The distance is the smallest over the link's collision geoms of the simulator's own
                      geom distance (`mj_geomDistance`) to a sphere of PROBE_RADIUS_M at the point, plus the sphere's
                      radius (negative inside a piece; PROBE_DISTMAX_M when nothing is nearer)}

The link contract: one body per link under the link's name; every kit joint one hinge of that name on the body of the
link it moves, whose nearest jointed ancestor is the link's parent; a body without a hinge belongs to the link of the
nearest hinge above it (the base link when there is none); the tool sites on the arms' last links; one actuator per
joint. The model coordinate of a joint is q = zero_offset_rad + sign x theta (calibration.json). The same code
evaluates the agent's description (in a confined child) and the true description (in the trusted process).
"""
import json
import math

import numpy as np

CONTACT_MARGIN = 0.02
LIMIT_TOL = 1e-9
PROBE_RADIUS_M = 0.0005     # the sphere the simulator measures a probe point by (its centre is the point)
PROBE_DISTMAX_M = 0.05      # a probe's distance is reported up to this (a point farther from every piece: this)
PROBE_NAME = "probe"        # the added sphere's name (a suffix keeps it apart from the model's own names)


def public_structure(robot_json):
    """The published contract a description is checked against (from the bundle's descriptor)."""
    rj = robot_json
    links = rj["links"]
    names = [L["name"] for L in links]
    return {
        "format": "ms-description-contract/2",
        "joints": list(rj["joint_order"]),
        "arms": {s: {"joints": a["joints"], "tool_site": a["tool_site"]} for s, a in rj["arms"].items()},
        "links": [{"name": L["name"], "joint": L["joint"], "parent": L["parent"], "arm": L["arm"]} for L in links],
        "joint_link": {j: v["link"] for j, v in rj["joints"].items()},
        "adjacent": [[names.index(a), names.index(b)] for a, b in rj["adjacent_links"]],
        "adjacent_names": [list(p) for p in rj["adjacent_links"]],
        "limits": {j: {"module": v["module"], "peak_Nm": v["peak_torque_Nm"], "speed_rad_s": v["no_load_speed_rad_s"],
                       "range_rad": list(v["range_rad"]), "nominal_hinge": v.get("nominal_hinge"),
                       "hinge_bands": v.get("hinge_bands")} for j, v in rj["joints"].items()},
    }


def _finite(a):
    return bool(np.all(np.isfinite(np.asarray(a, float))))


def numeric_problems(m, kitj_ids=None):
    """[text] for every model array a description's answers or limits use that holds a non-finite number, or a
    negative number where the quantity cannot be negative (mass, inertia, damping, friction, reflected inertia, geom
    size)."""
    out = []
    checks = [
        ("body masses", m.body_mass, True), ("body inertias", m.body_inertia, True), ("body centres", m.body_ipos, False),
        ("body inertia frames", m.body_iquat, False), ("body positions", m.body_pos, False),
        ("body orientations", m.body_quat, False), ("joint positions", m.jnt_pos, False),
        ("joint axes", m.jnt_axis, False), ("joint ranges", m.jnt_range, False),
        ("joint damping", m.dof_damping, True), ("joint friction", m.dof_frictionloss, True),
        ("reflected inertia (armature)", m.dof_armature, True),
        ("actuator gears", m.actuator_gear, False), ("actuator gains", m.actuator_gainprm, False),
        ("actuator biases", m.actuator_biasprm, False), ("actuator force ranges", m.actuator_forcerange, False),
        ("actuator control ranges", m.actuator_ctrlrange, False), ("joint actuator force ranges", m.jnt_actfrcrange, False),
        ("site positions", m.site_pos, False), ("site orientations", m.site_quat, False),
        ("geom positions", m.geom_pos, False), ("geom orientations", m.geom_quat, False),
        ("geom sizes", m.geom_size, True), ("geom margins", m.geom_margin, False),
        ("mesh vertices", m.mesh_vert, False), ("gravity", m.opt.gravity, False),
    ]
    for what, arr, nonneg in checks:
        a = np.asarray(arr, float)
        if a.size == 0:
            continue
        if not _finite(a):
            out.append("%s hold a number that is not finite" % what)
        elif nonneg and bool(np.any(a < 0)):
            out.append("%s hold a negative number" % what)
    if not (math.isfinite(float(m.opt.timestep)) and float(m.opt.timestep) > 0):
        out.append("the timestep is not a positive finite number")
    if not out:
        out.extend(nonfinite_arrays(m))
    return out


def _float_fields(obj):
    for name in dir(obj):
        if name.startswith("_"):
            continue
        try:
            a = getattr(obj, name)
        except Exception:  # a property the bindings do not expose on this model
            continue
        if isinstance(a, np.ndarray) and a.dtype.kind == "f":
            yield name, a
        elif isinstance(a, float):
            yield name, np.asarray([a])


def nonfinite_arrays(m):
    """[text] for every float array of the compiled model (and every float of its options, statistics and visual
    settings) that holds a number that is not finite."""
    out = []
    groups = [("", m), ("opt.", m.opt), ("stat.", m.stat)]
    for g in ("global_", "quality", "headlight", "map", "scale", "rgba"):
        sub = getattr(m.vis, g, None)
        if sub is not None:
            groups.append(("vis.%s." % g.rstrip("_"), sub))
    for prefix, obj in groups:
        for name, a in _float_fields(obj):
            if a.size and not bool(np.all(np.isfinite(a))):
                out.append("the compiled model's %s%s holds a number that is not finite" % (prefix, name))
    return out


def _within(v, hi):
    """True only when v is a finite number not above hi (a non-finite v fails)."""
    return bool(math.isfinite(v) and v <= hi)


def actuator_capability(m, mj, a, ji):
    """(largest joint torque the actuator `a` can apply to joint `ji`, the range that bounds it) from its gain, bias,
    control range, force range and the joint's actuator force range: the force is gain ctrl + b0 + b1 length +
    b2 velocity (length = gear q, velocity = gear qdot, the latter not bounded in a description), clamped to the force
    range, times the gear, clamped to the joint's actuator force range. inf when nothing bounds it."""
    inf = float("inf")
    gear = abs(float(m.actuator_gear[a, 0]))
    caps = []
    if m.actuator_forcelimited[a]:
        fr = m.actuator_forcerange[a]
        caps.append((gear * max(abs(float(fr[0])), abs(float(fr[1]))), "forcerange"))
    if m.actuator_ctrllimited[a]:
        cr = m.actuator_ctrlrange[a]
        g = abs(float(m.actuator_gainprm[a, 0]))
        b0, b1, b2 = (abs(float(m.actuator_biasprm[a, k])) for k in range(3))
        if int(m.actuator_biastype[a]) == int(mj.mjtBias.mjBIAS_NONE):
            b0 = b1 = b2 = 0.0
        if b2 > 0:
            c = inf
        else:
            if b1 > 0:
                if m.jnt_limited[ji]:
                    qmax = max(abs(float(m.jnt_range[ji, 0])), abs(float(m.jnt_range[ji, 1])))
                    lmax = gear * qmax
                else:
                    lmax = inf
            else:
                lmax = 0.0
            c = gear * (g * max(abs(float(cr[0])), abs(float(cr[1]))) + b0 + b1 * lmax)
        caps.append((c, "ctrlrange"))
    if m.jnt_actfrclimited[ji]:
        fr = m.jnt_actfrcrange[ji]
        caps.append((max(abs(float(fr[0])), abs(float(fr[1]))), "actuatorfrcrange"))
    caps = [(c if math.isfinite(c) else inf, w) for c, w in caps]
    if not caps:
        return inf, "forcerange"
    return min(caps)


def stated_speed_limit(m, mj, a):
    """The joint speed a velocity actuator's control range states (its control is a speed: gain kv, bias -kv x
    velocity and no length term), or None."""
    if not m.actuator_ctrllimited[a] or int(m.actuator_biastype[a]) != int(mj.mjtBias.mjBIAS_AFFINE):
        return None
    g = float(m.actuator_gainprm[a, 0])
    b1, b2 = float(m.actuator_biasprm[a, 1]), float(m.actuator_biasprm[a, 2])
    if b1 != 0.0 or not b2 < 0.0 or not abs(b2 + g) <= 1e-9 * max(1.0, abs(g)):
        return None
    gear = abs(float(m.actuator_gear[a, 0]))
    cr = m.actuator_ctrlrange[a]
    return max(abs(float(cr[0])), abs(float(cr[1]))) / gear if gear > 0 else float("inf")


def drive_limit_violations(m, mj, act, jid, limits):
    """[(joint, quantity, text)] of a compiled description against the selected modules' limits (published rules):
    one actuator per joint whose largest torque (`actuator_capability`) is bounded and inside the module's peak
    torque (the quantity named is the range that bounds it); a speed a velocity actuator states inside the module's
    no-load speed; the joint range set and inside the released design's range; stated friction, damping and
    reflected inertia not negative and inside the catalogue's bands. Every comparison is written so that a
    non-finite number fails."""
    out = []
    for j, L in limits.items():
        if j not in act or j not in jid:
            out.append((j, "actuator", "no actuator"))
            continue
        a = act[j]
        ji = jid[j]
        pk = float(L["peak_Nm"]) * (1 + LIMIT_TOL)
        cap, by = actuator_capability(m, mj, a, ji)
        if not math.isfinite(cap):
            out.append((j, by, "the actuator's torque is not bounded (no force range, control range or joint actuator "
                                "force range limits it)"))
        elif not _within(cap, pk):
            out.append((j, by, "the largest torque the actuator can apply (%.4g N m) exceeds the module's peak torque "
                               "(%.4g N m)" % (cap, float(L["peak_Nm"]))))
        sp = stated_speed_limit(m, mj, a)
        if sp is not None and L.get("speed_rad_s") is not None and \
                not _within(sp, float(L["speed_rad_s"]) * (1 + LIMIT_TOL)):
            out.append((j, "speed", "the speed the actuator states exceeds the module's no-load speed"))
        if not m.jnt_limited[ji]:
            out.append((j, "range", "the joint range is not set"))
        else:
            lo, hi = float(m.jnt_range[ji, 0]), float(m.jnt_range[ji, 1])
            dlo, dhi = L["range_rad"]
            if not (math.isfinite(lo) and math.isfinite(hi) and lo >= dlo - 1e-6 and hi <= dhi + 1e-6 and lo <= hi):
                out.append((j, "range", "the joint range exceeds the released design's range"))
        nh, bands = L.get("nominal_hinge") or {}, L.get("hinge_bands") or {}
        dof = int(m.jnt_dofadr[ji])
        stated = {"frictionloss": float(m.dof_frictionloss[dof]), "damping": float(m.dof_damping[dof]),
                  "armature": float(m.dof_armature[dof])}
        for q, v in stated.items():
            if not math.isfinite(v) or v < 0:
                out.append((j, q, "not a finite number of at least 0"))
                continue
            if v > 0 and q in nh and q in bands and nh[q] > 0:
                lo_b, hi_b = bands[q]
                if not (lo_b * nh[q] * (1 - 1e-6) <= v <= hi_b * nh[q] * (1 + 1e-6)):
                    out.append((j, q, "outside the catalogue's band for the module"))
    return out


def compile_mjcf(path, probe=False):
    """The compiled model of an MJCF file with the compiler on one thread (its thread pool would make the memory a
    compile needs depend on the host's core count; the model is the same). probe: a sphere of PROBE_RADIUS_M is added
    to the world body that collides with nothing (contype and conaffinity 0, no mass on a moving body: the model's
    answers are those of the file); returns (model, the sphere's geom id)."""
    import mujoco
    spec = mujoco.MjSpec.from_file(path)
    spec.compiler.usethread = False
    if not probe:
        return spec.compile()
    names = set(g.name for g in spec.geoms)
    name, k = PROBE_NAME, 0
    while name in names:
        k += 1
        name = "%s_%d" % (PROBE_NAME, k)
    g = spec.worldbody.add_geom()
    g.name = name
    g.type = mujoco.mjtGeom.mjGEOM_SPHERE
    g.size = [PROBE_RADIUS_M, 0.0, 0.0]
    g.contype = 0
    g.conaffinity = 0
    g.group = 5
    g.rgba = [0.0, 0.0, 0.0, 0.0]
    m = spec.compile()
    return m, int(m.geom(name).id)


class Description:
    def __init__(self, model_path, calibration, public, probes=False):
        """model_path: an MJCF file, or an already compiled MjModel. probes: compile the file with the probe sphere
        (`compile_mjcf(path, probe=True)`) so that `probe` answers."""
        import mujoco
        self.mj = mujoco
        self.public = public
        self.problems = []
        self.limit_violations = []
        self.probe_geom = None
        try:
            if isinstance(model_path, mujoco.MjModel):
                self.m = model_path
            elif probes:
                self.m, self.probe_geom = compile_mjcf(model_path, probe=True)
            else:
                self.m = compile_mjcf(model_path)
        except Exception as exc:  # the compiler's message names the element
            self.m = None
            self.problems.append("the model does not compile: %s" % str(exc).splitlines()[0][:300])
            return
        self.d = mujoco.MjData(self.m)
        self._contract(calibration)

    # ------------------------------------------------------------------ contract
    def _contract(self, cal):
        m, mj, P = self.m, self.mj, self.public
        probs = self.problems
        names = [m.joint(i).name for i in range(m.njnt)]
        kitj = P["joints"]
        for j in kitj:
            if j not in names:
                probs.append("joint %s is missing" % j)
            elif int(m.jnt_type[m.joint(j).id]) != int(mj.mjtJoint.mjJNT_HINGE):
                probs.append("joint %s is not a hinge" % j)
        extra = [n for n in names if n not in kitj]
        if extra:
            probs.append("joints that are not the kit's: %s" % extra[:6])
        for s, a in P["arms"].items():
            try:
                m.site(a["tool_site"])
            except KeyError:
                probs.append("site %s is missing" % a["tool_site"])
        bnames = {m.body(i).name: i for i in range(m.nbody)}
        lnames = [L["name"] for L in P["links"]]
        for ln in lnames:
            if ln not in bnames:
                probs.append("body %s (a link) is missing" % ln)
        probs.extend(numeric_problems(m))
        if probs:
            return
        # actuators: exactly one on every kit joint
        self.act = {}
        for i in range(m.nu):
            if int(m.actuator_trntype[i]) != int(mj.mjtTrn.mjTRN_JOINT):
                probs.append("actuator %s does not act on a joint" % m.actuator(i).name)
                continue
            jn = m.joint(int(m.actuator_trnid[i, 0])).name
            if jn in self.act:
                probs.append("joint %s has two actuators" % jn)
            self.act[jn] = i
        for j in kitj:
            if j not in self.act:
                probs.append("joint %s has no actuator" % j)
                continue
            i = self.act[j]
            if int(m.actuator_gaintype[i]) != int(mj.mjtGain.mjGAIN_FIXED) or not abs(m.actuator_gainprm[i, 0]) >= 1e-9:
                probs.append("actuator of %s: a fixed non-zero gain is needed" % j)
            if int(m.actuator_biastype[i]) not in (int(mj.mjtBias.mjBIAS_NONE), int(mj.mjtBias.mjBIAS_AFFINE)):
                probs.append("actuator of %s: bias is none or affine" % j)
            if not abs(m.actuator_gear[i, 0]) >= 1e-9:
                probs.append("actuator of %s: gear is zero" % j)
        # links: a body belongs to the link of the nearest kit hinge above it (the base link when there is none)
        self.jid = {j: m.joint(j).id for j in kitj}
        link_ix = {n: i for i, n in enumerate(lnames)}
        jl = {j: link_ix[P["joint_link"][j]] for j in kitj}
        hinge_of_body = {}
        for j, ji in self.jid.items():
            hinge_of_body.setdefault(int(m.jnt_bodyid[ji]), []).append(j)
        self.body_link = np.zeros(m.nbody, int)
        for b in range(m.nbody):
            x = b
            link = 0
            while x > 0:
                if x in hinge_of_body:
                    js = hinge_of_body[x]
                    if len(js) > 1:
                        probs.append("body %s carries more than one kit joint" % m.body(x).name)
                    link = jl[js[0]]
                    break
                x = int(m.body_parentid[x])
            self.body_link[b] = link
        for li, L in enumerate(P["links"]):
            b = bnames[L["name"]]
            if L["joint"] is None:
                if int(self.body_link[b]) != li:
                    probs.append("body %s (the base link) lies below a kit joint" % L["name"])
                continue
            if int(m.jnt_bodyid[self.jid[L["joint"]]]) != b:
                probs.append("joint %s is not on the body of its link %s" % (L["joint"], L["name"]))
                continue
            par = int(m.body_parentid[b])
            if int(self.body_link[par]) != link_ix[L["parent"]]:
                probs.append("link %s does not hang from link %s" % (L["name"], L["parent"]))
        for s, a in P["arms"].items():
            sb = int(m.site_bodyid[m.site(a["tool_site"]).id])
            last = a["joints"][-1]
            if int(self.body_link[sb]) != jl[last]:
                probs.append("site %s is not on the arm's last link" % a["tool_site"])
        # calibration
        cj = (cal or {}).get("joints") if isinstance(cal, dict) else None
        if not isinstance(cj, dict):
            probs.append("calibration.json has no 'joints' object")
            return
        self.sign = np.zeros(len(kitj))
        self.zero = np.zeros(len(kitj))
        for i, j in enumerate(kitj):
            e = cj.get(j)
            if not isinstance(e, dict):
                probs.append("calibration of %s is missing" % j)
                continue
            s, z = e.get("sign"), e.get("zero_offset_rad")
            if s not in (1, -1) or isinstance(s, bool):
                probs.append("calibration of %s: sign is 1 or -1" % j)
                continue
            if not isinstance(z, (int, float)) or isinstance(z, bool) or not math.isfinite(z) or not abs(z) <= 2 * math.pi:
                probs.append("calibration of %s: zero_offset_rad is a finite number of at most 2 pi" % j)
                continue
            self.sign[i], self.zero[i] = float(s), float(z)
        if probs:
            return
        self.limit_violations = []
        if P.get("limits"):
            self.limit_violations = drive_limit_violations(m, mj, self.act, self.jid, P["limits"])
        self.qadr = np.array([m.jnt_qposadr[self.jid[j]] for j in kitj])
        self.dadr = np.array([m.jnt_dofadr[self.jid[j]] for j in kitj])
        self.site = {s: m.site(a["tool_site"]).id for s, a in P["arms"].items()}
        col = (m.geom_contype != 0) | (m.geom_conaffinity != 0)
        m.geom_margin[col] = CONTACT_MARGIN
        m.geom_gap[:] = 0.0
        self.geom_link = self.body_link[m.geom_bodyid]
        self.adj = set(tuple(sorted(p)) for p in P["adjacent"])
        self.link_geoms = {}
        for g in np.nonzero(col)[0]:
            self.link_geoms.setdefault(int(self.geom_link[g]), []).append(int(g))
        self.link_geoms = {k: np.asarray(v, int) for k, v in self.link_geoms.items()}
        self.link_body = [int(bnames[ln]) for ln in lnames]

    @property
    def ok(self):
        return not self.problems

    # ------------------------------------------------------------------ evaluation
    def _set(self, theta):
        th = np.asarray(theta, float)
        q = self.zero + self.sign * th
        self.d.qpos[:] = self.m.qpos0
        self.d.qpos[self.qadr] = q
        self.d.qvel[:] = 0.0

    def kin(self, theta):
        self._set(theta)
        self.mj.mj_kinematics(self.m, self.d)
        out = {}
        for s, i in self.site.items():
            out[s] = [float(v) for v in self.d.site_xpos[i]] + [float(v) for v in self.d.site_xmat[i]]
        return out

    def grav(self, theta):
        mj, m, d = self.mj, self.m, self.d
        self._set(theta)
        mj.mj_kinematics(m, d)
        mj.mj_comPos(m, d)
        mj.mj_crb(m, d)
        mj.mj_rne(m, d, 0, d.qfrc_bias)
        out = []
        for i, j in enumerate(self.public["joints"]):
            a = self.act[j]
            tau = float(d.qfrc_bias[self.dadr[i]])
            q = float(d.qpos[self.qadr[i]])
            bias = 0.0
            if int(m.actuator_biastype[a]) == int(mj.mjtBias.mjBIAS_AFFINE):
                bias = float(m.actuator_biasprm[a, 0] + m.actuator_biasprm[a, 1] * q * m.actuator_gear[a, 0])
            out.append((tau / float(m.actuator_gear[a, 0]) - bias) / float(m.actuator_gainprm[a, 0]))
        return out

    def col(self, theta):
        mj, m, d = self.mj, self.m, self.d
        self._set(theta)
        mj.mj_kinematics(m, d)
        mj.mj_collision(m, d)
        best = {}
        gl = self.geom_link
        for k in range(d.ncon):
            c = d.contact[k]
            la, lb = int(gl[c.geom1]), int(gl[c.geom2])
            if la > lb:
                la, lb = lb, la
            if la == lb or (la, lb) in self.adj:
                continue
            dist = float(c.dist)
            if dist < best.get((la, lb), 1e9):
                best[(la, lb)] = dist
        return [[a, b, v] for (a, b), v in sorted(best.items())]

    def link_frames(self):
        """[(position, rotation 3 x 3) of each link's frame (its body's) in the model's world] at the model's
        reference configuration (qpos0), with the kinematics computed there: the frame a probe point is given in."""
        mj, m, d = self.mj, self.m, self.d
        d.qpos[:] = m.qpos0
        d.qvel[:] = 0.0
        mj.mj_kinematics(m, d)
        return [(d.xpos[b].copy(), d.xmat[b].reshape(3, 3).copy()) for b in self.link_body]

    def probe(self, points):
        """[signed distance of each point [link, x, y, z] (in the link's own frame) to the link's collision pieces]
        (see the module text): the point is placed by the link's frame at the reference configuration, where the
        link's geoms stand in the same place relative to it as at every posture; geoms are visited nearest bounding
        sphere first and the visit ends where no geom's bounding sphere can be nearer than the distance found."""
        mj, m, d = self.mj, self.m, self.d
        if self.probe_geom is None:
            raise RuntimeError("the description was compiled without the probe sphere")
        frames = self.link_frames()
        sid = self.probe_geom
        r = PROBE_RADIUS_M
        out = []
        for pt in points:
            L = int(pt[0])
            if not 0 <= L < len(frames):
                out.append(float(PROBE_DISTMAX_M))
                continue
            x, R = frames[L]
            p = x + R @ np.asarray(pt[1:4], float)
            best = PROBE_DISTMAX_M
            gs = self.link_geoms.get(L)
            if gs is not None and len(gs):
                rb = m.geom_rbound[gs]
                lb = np.linalg.norm(d.geom_xpos[gs] - p, axis=1) - rb
                lb[rb <= 0] = -np.inf               # a geom without a bounding sphere (a plane) is always visited
                order = np.argsort(lb, kind="stable")
                d.geom_xpos[sid] = p
                for k in order:
                    if lb[k] > best:
                        break
                    v = float(mj.mj_geomDistance(m, d, int(gs[k]), sid, best, None)) + r
                    if v < best:
                        best = v
            out.append(float(best) if math.isfinite(best) else float("nan"))
        return out

    def answers(self, readings):
        out = {"kin": [self.kin(t) for t in readings.get("kin", [])],
               "grav": [self.grav(t) for t in readings.get("grav", [])],
               "col": [self.col(t) for t in readings.get("col", [])]}
        if readings.get("probe"):
            out["probe"] = [self.probe(r["points"]) for r in readings["probe"]]
        return out


def answers_finite(ans):
    """True when every number of the answers is finite."""
    try:
        for row in ans.get("kin", []):
            for v in row.values():
                if not _finite(v):
                    return False
        for row in ans.get("grav", []):
            if not _finite(row):
                return False
        for row in ans.get("col", []):
            for _, _, v in row:
                if not math.isfinite(float(v)):
                    return False
        for row in ans.get("probe", []):
            if not _finite(row):
                return False
    except (TypeError, ValueError, AttributeError):
        return False
    return True


CALIBRATION_CAPS = {"bytes": 1 << 20, "depth": 32}


def json_depth(text):
    """The deepest nesting of objects and arrays in a JSON text (brackets inside strings not counted)."""
    depth = top = 0
    in_str = esc = False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "[{":
            depth += 1
            top = max(top, depth)
        elif ch in "]}":
            depth -= 1
    return top


def load_calibration(path):
    """calibration.json as strict JSON (NaN and infinity refused), at most CALIBRATION_CAPS["bytes"] bytes and nested
    at most CALIBRATION_CAPS["depth"] levels deep."""
    cap, deep = CALIBRATION_CAPS["bytes"], CALIBRATION_CAPS["depth"]
    try:
        with open(path, "rb") as f:
            data = f.read(cap + 1)
        if len(data) > cap:
            raise ValueError("calibration.json is larger than %d bytes" % cap)
        text = data.decode("utf-8")
        if json_depth(text) > deep:
            raise ValueError("calibration.json is nested deeper than %d levels" % deep)
        return loads_strict(text)
    except (OSError, ValueError, RecursionError) as exc:
        return {"_error": str(exc)[:200]}


def _refuse_constant(name):
    raise ValueError("%s is not a number of plain JSON" % name)


def _strict_float(text):
    v = float(text)
    if not math.isfinite(v):
        raise ValueError("%s is not a finite number" % text[:40])
    return v


def _strict_int(text):
    v = int(text)
    if abs(v) >= 1 << 63:
        raise ValueError("an integer of %d digits" % len(text))
    return v


def loads_strict(data, max_bytes=64 << 20):
    """JSON text (bytes or str) with NaN, infinity, overflowing literals (1e999) and integers of 2**63 or more
    refused."""
    if isinstance(data, (bytes, bytearray)):
        if len(data) > max_bytes:
            raise ValueError("too large")
        data = bytes(data).decode("utf-8")
    elif isinstance(data, str) and len(data) > max_bytes:
        raise ValueError("too large")
    return json.loads(data, parse_constant=_refuse_constant, parse_float=_strict_float, parse_int=_strict_int)
