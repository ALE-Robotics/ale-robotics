"""The station's published acceptance procedure for any serial dual-arm design (requirements and sizing).

A design is turned into a MuJoCo model of two serial chains on a fixed base, placed in the station frame S by its
mount: from a sketch (gate 01: the designer's joint axes, pivots, ranges and estimated link masses) or from a compiled
kit (gate 02: the works' computed masses). The procedure then checks, for every tool pose the requirement
specification lists:

  reach     numerical inverse kinematics (damped least squares, from every start of `seeds`: the design zero, the park
            posture and postures drawn by a fixed generator) reaches the pose from at least one start within the
            position and angle tolerance with every joint at least the joint margin inside its range
  torque    at that solution, the static joint torques with the payload at the tool, and with the push force along the
            palm (no payload), each against the joint module's rated torque x the derating
  speed     the joint speeds for the rated tool speed along +-x, +-y, +-z of S (orientation held, minimum-norm
            solution) against the module's rated speed x the speed derating

and at park: every joint pivot and tool point inside the robot bay.

    robot = robot_from_sketch(sketch, bom, catalogue)   or   robot_from_kit(kit)
    report = acceptance(robot, urs, catalogue)          -> {"passed": bool, "items": [...], "poses": [...]}
"""
import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
URS_PATH = os.path.join(HERE, "urs.json")
G = 9.81


def load_urs(path=None):
    """the requirement specification (`path`: another specification, for tests and the works' development regime)"""
    with open(path or URS_PATH) as f:
        return json.load(f)


def _rpm(x):
    return float(x) * 2.0 * math.pi / 60.0


def _Rz(yaw_deg):
    a = math.radians(float(yaw_deg))
    return np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])


class Robot(object):
    """two serial chains in S: per arm the joints (name, pivot, axis, range in R), the links' mass properties, the
    tool frame on the last link, the module of each joint"""

    def __init__(self, mount, arms, base_points=None):
        self.mount = mount
        self.arms = arms                  # {arm: {"joints": [...], "links": [...], "tool": {...}}}
        self.base_points = base_points or []
        self._build()

    def _build(self):
        import mujoco
        spec = mujoco.MjSpec()
        spec.compiler.degree = False
        spec.option.gravity = [0.0, 0.0, -G]
        T = np.eye(4)
        T[:3, :3] = _Rz(self.mount["yaw_deg"])
        T[:3, 3] = self.mount["xyz"]
        self.T_SR = T
        base = spec.worldbody.add_body(name="base", pos=T[:3, 3].tolist(), quat=_quat(T[:3, :3]).tolist())
        base.add_geom(type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[0.001, 0, 0], contype=0, conaffinity=0, mass=0.0)
        self.joint_names = {}
        for arm, A in self.arms.items():
            parent, porg = base, np.zeros(3)
            names = []
            for j, L in zip(A["joints"], A["links"]):
                org = np.asarray(j["pivot"], float)
                b = parent.add_body(name="%s_link_%s" % (arm, j["name"]), pos=(org - porg).tolist())
                ax = np.asarray(j["axis"], float)
                ax = ax / np.linalg.norm(ax)
                b.add_joint(name=j["name"], type=mujoco.mjtJoint.mjJNT_HINGE, axis=ax.tolist(), pos=[0, 0, 0],
                            range=[float(j["range"][0]), float(j["range"][1])], limited=mujoco.mjtLimited.mjLIMITED_TRUE)
                m = max(float(L["mass_kg"]), 1e-6)
                b.mass = m
                b.ipos = (np.asarray(L["com"], float) - org).tolist()
                I = L.get("inertia")
                if I is not None:
                    w, V = np.linalg.eigh(np.asarray(I, float))
                    if np.linalg.det(V) < 0:
                        V[:, 0] *= -1
                    b.inertia = np.maximum(w, 1e-9).tolist()
                    b.iquat = _quat(V).tolist()
                else:
                    b.inertia = [1e-6, 1e-6, 1e-6]
                b.explicitinertial = True
                names.append(j["name"])
                parent, porg = b, org
            t = A["tool"]
            z = np.asarray(t["z_axis"], float)
            x = np.asarray(t["x_axis"], float)
            x = x - np.dot(x, z) * z
            R = np.column_stack([x / np.linalg.norm(x), np.cross(z, x) / np.linalg.norm(np.cross(z, x)), z / np.linalg.norm(z)])
            parent.add_site(name=arm + "_tool", pos=(np.asarray(t["pos"], float) - porg).tolist(), quat=_quat(R).tolist())
            self.joint_names[arm] = names
        self.model = spec.compile()
        self.data = mujoco.MjData(self.model)
        m = self.model
        self.qadr = {n: int(m.jnt_qposadr[m.joint(n).id]) for a in self.joint_names for n in self.joint_names[a]}
        self.dadr = {n: int(m.jnt_dofadr[m.joint(n).id]) for a in self.joint_names for n in self.joint_names[a]}
        self.range = {n: tuple(m.jnt_range[m.joint(n).id]) for a in self.joint_names for n in self.joint_names[a]}

    def set_q(self, q):
        import mujoco
        self.data.qpos[:] = 0.0
        for n, v in q.items():
            self.data.qpos[self.qadr[n]] = v
        self.data.qvel[:] = 0.0
        mujoco.mj_forward(self.model, self.data)

    def tool(self, arm):
        s = self.model.site(arm + "_tool").id
        return self.data.site_xpos[s].copy(), self.data.site_xmat[s].reshape(3, 3).copy()

    def jac(self, arm):
        import mujoco
        m, d = self.model, self.data
        jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
        mujoco.mj_jacSite(m, d, jp, jr, m.site(arm + "_tool").id)
        cols = [self.dadr[n] for n in self.joint_names[arm]]
        return jp[:, cols], jr[:, cols]

    def gravity(self, arm):
        """joint torques that hold the arm against gravity at the current posture"""
        return np.array([self.data.qfrc_bias[self.dadr[n]] for n in self.joint_names[arm]])

    def points_S(self, q):
        """joint pivots and tool points at q, in S"""
        self.set_q(q)
        pts = []
        for arm, names in self.joint_names.items():
            for n in names:
                pts.append(self.data.xanchor[self.model.joint(n).id].copy())
            pts.append(self.tool(arm)[0])
        return np.array(pts)


def _quat(R):
    import mujoco
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, np.asarray(R, float).flatten())
    return q


def robot_from_sketch(sketch, catalogue=None):
    """the gate-01 model: the sketch's joints and estimated link masses (point masses at the stated centres)"""
    arms = {}
    for arm, A in sketch["arms"].items():
        js = [{"name": j["name"], "pivot": j["pivot"], "axis": j["axis"], "range": j["range"]} for j in A["joints"]]
        links = [{"mass_kg": L["mass_kg"], "com": L["com"]} for L in A["links"]]
        arms[arm] = {"joints": js, "links": links, "tool": {"pos": A["tool"]["pos"], "z_axis": A["tool"]["z_axis"], "x_axis": A["tool"]["x_axis"]}}
    return Robot(sketch["mount"], arms)


def robot_from_kit(kit, mount=None):
    """the gate-02 model: the compiled kit's links (bodies joined rigidly, base unit fixed) with the works' masses"""
    import mujoco
    bodies = kit["bodies"]
    jl = kit["joint_links"]
    chains = kit.get("chains")
    link_of = {b: bb.get("link") or b for b, bb in bodies.items()}
    arms = {}
    for arm, js in chains.items():
        joints, links = [], []
        for j in js:
            v = kit["joints"][j]
            joints.append({"name": j, "pivot": v["anchor_arm"], "axis": v["axis_arm"], "range": v["range"]})
            dl = link_of[jl[j][1]]
            M, mom, I0 = 0.0, np.zeros(3), np.zeros((3, 3))
            for b, bb in bodies.items():
                if link_of[b] != dl or bb.get("mass_kg", 0) <= 0:
                    continue
                m = float(bb["mass_kg"])
                c = np.asarray(bb["T_design_arm"], float)[:3, 3] + np.asarray(bb["com_m"], float)
                R = np.zeros(9)
                mujoco.mju_quat2Mat(R, np.asarray(bb["inertia_quat"], float))
                R = R.reshape(3, 3)
                Ic = R @ np.diag(bb["inertia_diag"]) @ R.T
                M += m
                mom += m * c
                I0 += Ic + m * (np.dot(c, c) * np.eye(3) - np.outer(c, c))
            com = mom / M if M > 0 else np.asarray(v["anchor_arm"], float)
            Ic = I0 - M * (np.dot(com, com) * np.eye(3) - np.outer(com, com)) if M > 0 else None
            links.append({"mass_kg": M, "com": com.tolist(), "inertia": Ic})
        t = kit["tools"][arm + "_tool"]
        o = np.asarray(bodies[t["body"]]["T_design_arm"], float)[:3, 3]
        arms[arm] = {"joints": joints, "links": links,
                     "tool": {"pos": (o + np.asarray(t["pos_m"], float)).tolist(), "z_axis": t["z_axis"], "x_axis": t["x_axis"]}}
    return Robot(mount or kit["mount"], arms)


def ik(robot, arm, p_S, z_S, q0, ranges, tol_pos, tol_ang, iters=200):
    """damped least squares toward a tool position and a tool z direction (rotation about z free), joints kept in
    `ranges`; -> (q dict, pos error, angle error rad)"""
    names = robot.joint_names[arm]
    q = np.array([q0.get(n, 0.0) for n in names], float)
    lo = np.array([ranges[n][0] for n in names])
    hi = np.array([ranges[n][1] for n in names])
    q = np.clip(q, lo, hi)
    z_S = np.asarray(z_S, float) / np.linalg.norm(z_S)
    best = None
    lam = 0.02
    for _ in range(iters):
        robot.set_q(dict(zip(names, q)))
        p, R = robot.tool(arm)
        ep = np.asarray(p_S, float) - p
        z = R[:, 2]
        er = np.cross(z, z_S)
        ang = math.atan2(np.linalg.norm(er), float(np.dot(z, z_S)))
        if best is None or np.linalg.norm(ep) + 0.05 * ang < best[1] + 0.05 * best[2]:
            best = (q.copy(), float(np.linalg.norm(ep)), ang)
        if np.linalg.norm(ep) <= tol_pos and ang <= tol_ang:
            break
        jp, jr = robot.jac(arm)
        # the angular error only across z (rotation about the tool's z left free)
        P = np.eye(3) - np.outer(z, z)
        J = np.vstack([jp, 0.3 * (P @ jr)])
        if ang > 1e-9 and np.linalg.norm(er) > 1e-12:
            erv = er / np.linalg.norm(er) * ang
        else:
            erv = np.zeros(3) if ang < 1.0 else np.cross(z, ref_perp(z)) * ang
        e = np.concatenate([ep, 0.3 * erv])
        dq = J.T @ np.linalg.solve(J @ J.T + lam * lam * np.eye(6), e)
        n = np.linalg.norm(dq)
        if n > 0.3:
            dq *= 0.3 / n
        q = np.clip(q + dq, lo, hi)
    return dict(zip(names, best[0])), best[1], best[2]


def envelope_speed(module, torque):
    """the speed (rad/s) a module reaches at |torque| on its catalogue speed-torque envelope (knots [[speed, torque],
    ...] with the torque falling with speed); 0 beyond the peak"""
    env = (module.get("drive") or {}).get("envelope_rad_s_Nm")
    t = abs(float(torque))
    if not env:
        f = module["figures"]
        return _rpm(f["no_load_speed_rpm"]) * max(0.0, 1.0 - t / float(f["peak_torque_Nm"]))
    pts = [(float(w), float(T)) for w, T in env]
    if t > pts[0][1]:
        return 0.0
    best = 0.0
    for (w0, T0), (w1, T1) in zip(pts[:-1], pts[1:]):
        if T0 >= t >= T1:
            w = w1 if T0 == T1 else w0 + (w1 - w0) * (T0 - t) / (T0 - T1)
            best = max(best, w)
        elif t <= T1:
            best = max(best, w1)
    return best


def _worst_ratio(robot, arm, P, urs, fig, der):
    g = robot.gravity(arm)
    jp, _jr = robot.jac(arm)
    palm = np.asarray(P["palm"], float) / np.linalg.norm(P["palm"])
    w = 0.0
    for case in urs["load_cases"]:
        F = np.array([0.0, 0.0, -float(case["payload_kg"]) * G]) - float(case["push_N"]) * palm
        tau = g - jp.T @ F
        for k, n in enumerate(robot.joint_names[arm]):
            w = max(w, abs(float(tau[k])) / (float(fig[n][case["limit"]]) * der))
    return w


def ref_perp(z):
    a = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
    v = np.cross(z, a)
    return v / np.linalg.norm(v)


def seeds(robot, arm, park, n=8, seed=11):
    """the starts of the inverse kinematics: the design zero, the park posture and `n` postures with every joint drawn
    evenly within its range by a generator of a fixed seed (the same draw at every call)"""
    names = robot.joint_names[arm]
    rng = np.random.default_rng(seed)
    out = [{k: 0.0 for k in names}, {k: park.get(k, 0.0) for k in names}]
    for _ in range(n):
        out.append({k: float(rng.uniform(*robot.range[k])) for k in names})
    return out


def acceptance(robot, urs, catalogue, modules, park, bay=None):
    """the procedure. `modules` = {joint: catalogue id}; `park` = {joint: rad}; `bay` = the standard's bay block.
    -> {"passed", "items": [{"id", "ok", "public"}], "poses": [per pose numbers]}"""
    jm = catalogue["joint_modules"]
    margin = math.radians(urs["joint_margin_deg"])
    tol_p, tol_a = urs["reach_tol"]["pos_m"], math.radians(urs["reach_tol"]["ang_deg"])
    items, rows = [], []
    for jn in robot.range:
        if jn not in modules or modules[jn] not in jm:
            items.append({"id": "bom.%s" % jn, "ok": False, "public": "joint %s has no catalogue joint module" % jn})
    if any(not it["ok"] for it in items):
        return {"passed": False, "items": items, "poses": []}
    shrunk = {n: (r[0] + margin, r[1] - margin) for n, r in robot.range.items()}
    for n, (a, b) in shrunk.items():
        if a > b:
            shrunk[n] = ((a + b) / 2, (a + b) / 2)
    fig = {n: jm[modules[n]]["figures"] for n in robot.range}
    der = float(urs.get("torque_derating", 1.0))
    nseed = int((urs.get("ik") or {}).get("seeds", 8))
    iters = int((urs.get("ik") or {}).get("iterations", 200))
    for P in urs["poses"]:
        arms = list(robot.joint_names) if P["arm"] == "either" else [P["arm"]]
        sols, best = [], None
        for arm in arms:
            for s in seeds(robot, arm, park, n=nseed):
                q, ep, ea = ik(robot, arm, P["p_S"], P["palm"], s, shrunk, tol_p, tol_a, iters=iters)
                if ep <= tol_p and ea <= tol_a:
                    sols.append((arm, q, ep, ea))
                elif best is None or ep + 0.05 * ea < best[2] + 0.05 * best[3]:
                    best = (arm, q, ep, ea)
        reached = bool(sols)
        if reached:
            # the posture judged: among the solutions found, the one with the smallest worst torque ratio
            scored = []
            for arm_, q_, ep_, ea_ in sols:
                robot.set_q(q_)
                scored.append((_worst_ratio(robot, arm_, P, urs, fig, der), arm_, q_, ep_, ea_))
            scored.sort(key=lambda t: t[0])
            arm, q, ep, ea = scored[0][1], scored[0][2], scored[0][3], scored[0][4]
        else:
            arm, q, ep, ea = best
        row = {"id": P["id"], "arm": arm, "reached": reached, "pos_err_mm": round(ep * 1000, 2), "ang_err_deg": round(math.degrees(ea), 2)}
        items.append({"id": "reach.%s" % P["id"], "ok": reached,
                      "public": "pose %s (%s arm): %s; position error %.1f mm, palm error %.1f deg (tolerances %.1f mm, %.1f deg, joints %.0f deg inside their ranges)"
                                % (P["id"], arm, "reached" if reached else "NOT reached", ep * 1000, math.degrees(ea), tol_p * 1000,
                                   math.degrees(tol_a), urs["joint_margin_deg"])})
        if reached:
            robot.set_q(q)
            names = robot.joint_names[arm]
            g = robot.gravity(arm)
            jp, jr = robot.jac(arm)
            palm = np.asarray(P["palm"], float) / np.linalg.norm(P["palm"])
            worst, taus = None, {}
            for case in urs["load_cases"]:
                F = np.array([0.0, 0.0, -float(case["payload_kg"]) * G]) - float(case["push_N"]) * palm
                tau = g - jp.T @ F
                taus[case["id"]] = tau
                for k, n in enumerate(names):
                    lim = float(fig[n][case["limit"]]) * der
                    r = abs(float(tau[k])) / lim
                    if worst is None or r > worst[0]:
                        worst = (r, n, case["id"], float(tau[k]), lim)
            row["torque_worst"] = {"joint": worst[1], "case": worst[2], "torque_Nm": round(worst[3], 3), "allowed_Nm": round(worst[4], 3),
                                   "ratio": round(worst[0], 3)}
            items.append({"id": "torque.%s" % P["id"], "ok": worst[0] <= 1.0,
                          "public": "pose %s: largest static torque against its limit %.2f N m at %s (%s case) against %.2f N m (ratio %.3f)"
                                    % (P["id"], abs(worst[3]), worst[1], worst[2], worst[4], worst[0])})
            J = np.vstack([jp, jr])
            v = urs["tool_speed_m_s"]
            tau_s = taus.get(urs.get("speed_case", "payload"), g)
            wq = None
            for dvec in ([1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]):
                tw = np.concatenate([v * np.asarray(dvec, float), np.zeros(3)])
                qd = J.T @ np.linalg.solve(J @ J.T + 1e-6 * np.eye(6), tw)
                for k, n in enumerate(names):
                    w_allowed = envelope_speed(jm[modules[n]], tau_s[k])
                    r = abs(float(qd[k])) / max(w_allowed, 1e-9)
                    if wq is None or r > wq[0]:
                        wq = (r, n, float(qd[k]), dvec, w_allowed)
            row["speed_worst"] = {"joint": wq[1], "speed_rad_s": round(wq[2], 3), "allowed_rad_s": round(wq[4], 3), "ratio": round(wq[0], 3)}
            items.append({"id": "speed.%s" % P["id"], "ok": wq[0] <= 1.0,
                          "public": "pose %s: largest joint speed %.2f rad/s at %s for %.2f m/s along %s against %.2f rad/s from the module's speed-torque envelope"
                                    % (P["id"], abs(wq[2]), wq[1], v, wq[3], wq[4])})
        rows.append(row)
    if bay is not None:
        pts = robot.points_S(park)
        k = bay["robot_keep_in_S"]
        lo = np.array([k["x"][0], k["y"][0], k["z"][0]])
        hi = np.array([k["x"][1], k["y"][1], k["z"][1]])
        out = np.maximum(lo - pts, 0) + np.maximum(pts - hi, 0)
        worst = float(np.max(np.linalg.norm(out, axis=1)))
        items.append({"id": "bay.park_points", "ok": worst <= 0.0,
                      "public": "at park every joint pivot and tool point inside the bay: %s (farthest outside %.1f mm)"
                                % ("yes" if worst <= 0 else "NO", worst * 1000)})
    return {"passed": all(i["ok"] for i in items), "items": items, "poses": rows}


def render_markdown(urs):
    """the requirement specification as text (urs.md is generated from urs.json by this function)"""
    L = ["# %s" % urs["title"], "", "Generated from `urs.json` (format `%s`, issue %s). Frame: %s." % (urs["format"], urs["issue"], urs["frame"]), ""]
    rd = urs["rated_duty"]
    L += ["## 1. The station's rated duty", ""]
    for k in ("parcels", "belt", "labels", "due"):
        L.append("- %s: %s." % (k.capitalize(), rd[k]))
    L += ["", rd["beyond"], ""]
    du = urs["duty"]
    ww = du["work_window_S"]
    dv = urs["derivation"]
    L += ["## 2. What a platform must at least do, and why", "",
          "| item | rated | peak | derivation |", "|---|---|---|---|",
          "| work window (S) | x %s, y %s, z %s m | | %s |" % (ww["x"], ww["y"], ww["z"], dv["work_window_S"]),
          "| payload per arm at the tool point | %s kg | %s kg | %s; %s |" % (du["payload_kg"], du["peak_payload_kg"], dv["payload_kg"], dv["peak_payload_kg"]),
          "| push along the palm | %s N | %s N | %s; %s |" % (du["push_N"], du["peak_push_N"], dv["push_N"], dv["peak_push_N"]),
          "| tool speed | %s m/s | | %s |" % (du["tool_speed_m_s"], dv["tool_speed_m_s"]),
          "| handling cycle of one carton | at most %s s | | %s |" % (du["cycle_s"], dv["cycle_s"]), ""]
    L += ["## 3. Acceptance procedure (the works run it at the requirements review and again, with the works' computed masses, at the design review)", "",
          "1. The design's two serial chains are placed in the station frame by the mount.",
          "2. Reach, for every listed tool pose: damped least squares inverse kinematics runs from %d starts of the arm (of either arm where the pose names either), at most %d iterations each: the design zero, the park posture and %d postures with every joint drawn evenly within its range by a fixed generator (the same draw at every run). From at least one start it must reach the point within %s mm and the palm direction within %s deg, with every joint at least %s deg inside its range (a joint whose range is narrower than twice that is held at the middle of its range). The design checker that the works deliver when stage 1 opens runs the same starts."
          % (urs["ik"]["seeds"] + 2, urs["ik"]["iterations"], urs["ik"]["seeds"], urs["reach_tol"]["pos_m"] * 1000, urs["reach_tol"]["ang_deg"], urs["joint_margin_deg"]),
          "3. Torque: at the solution with the smallest worst torque ratio, for each load case below, every joint's static torque (gravity of the arm plus the case's load at the tool point) must stay within the case's limit x %s." % urs["torque_derating"]]
    for c in urs["load_cases"]:
        L.append("   - `%s`: payload %s kg, push %s N along the palm; limit: the module's `%s`." % (c["id"], c["payload_kg"], c["push_N"], c["limit"]))
    L += ["4. Tool speed, at every listed pose: %s; the torque of the `%s` case." % (urs["notes"]["speed"], urs["speed_case"]),
          "5. Bay: at park every joint pivot and tool point lies inside the robot bay of the site's public sheet (the design review checks the whole robot with the site's install check).",
          "6. The hand-in's own figures: %s." % urs["notes"]["requirements"], "",
          "## 4. Tool poses (palm = the tool frame's +z)", "", "| id | arm | point in S (m) | palm direction | what the job needs there |", "|---|---|---|---|---|"]
    for p in urs["poses"]:
        L.append("| %s | %s | %s | %s | %s |" % (p["id"], p["arm"], p["p_S"], p["palm"], p["need"]))
    L += ["", "## 5. Notes", ""] + ["- %s: %s" % (k, v) for k, v in urs["notes"].items()] + [""]
    return "\n".join(L)


if __name__ == "__main__":
    import sys as _sys
    if "--write" in _sys.argv:
        with open(os.path.join(HERE, "urs.md"), "w") as _f:
            _f.write(render_markdown(load_urs()))
