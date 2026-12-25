"""The survey's scene for MuJoCo's classic renderer: the station's drawn set from the render bundle (the hall, the
conveyor, the cell's hardware: one mesh and one textured material per bundle material), the head camera's station
bracket, and the survey's references (the graduated staff on the datum mark, the datum mark, the tape line marks, the
target board, the reference carton). Drawing only: no geom collides, no body moves except the board and the carton
(mocap bodies placed per shot). The static set stands as installed: the parts the station's look rule moves (the
station package's ``look_motion.static_plan``) are drawn where this truth's installation puts them
(``installed_parts``).

    scene = SurveyScene(render_dir, truth)       # compiles once
    scene.place_board(pose or None); scene.place_carton(pose or None)
    rgb, depth = scene.shot(pos, R_cv, fovy_deg, width, height)     # R_cv: camera axes (OpenCV) in S

The references' geometry is ``REFERENCES`` (published in the survey pack's description).
"""

from __future__ import annotations

import json
import math
import os
import sys

import mujoco
import numpy as np

__all__ = ["REFERENCES", "SurveyScene", "tape_marks", "MOVED_KEYS", "look_rule", "installed_motions",
           "installed_parts"]

# the survey's references (what the pack documents)
REFERENCES = {
    "staff": {"length_m": 2.0, "section_m": 0.04, "band_m": 0.1,
              "note": "a graduated staff 2.000 m long, 40 mm square, alternating white and black bands of 100 mm "
                      "from its foot (the first band white), a red band of 20 mm centred on each whole metre "
                      "(1 m and 2 m at its top end); it stands plumb with its foot centred on the datum mark"},
    "datum_mark": {"radius_m": 0.015, "plate_thickness_m": 0.01,
                   "note": "a black disc of 30 mm with a white cross, on the top face of the robot's floor plate; the "
                           "station frame's origin lies on the hall floor 10 mm below its centre (the plate is 10 mm "
                           "thick); the plate's long edges (0.72 m) run along x, toward the conveyor"},
    "board": {"size_m": [0.30, 0.20], "thickness_m": 0.003, "square_m": 0.05, "squares": [6, 4],
              "note": "a flat white board 300 x 200 x 3 mm printed edge to edge with a 6 x 4 chequer of 50 mm squares "
                      "(the squares at two opposite corners black), lying flat on the belt"},
    "tape": {"width_m": 0.019,
             "note": "line marks: tape strips 19 mm wide across the top of the far rail and of the near guide or the "
                     "lip, the line running through the strip's centre; yellow: the two ends of the set-down zone; "
                     "blue: the two ends of the indexing zone; red: the scan line"},
    "carton": {"size_m": [0.30, 0.20, 0.15], "mass_kg": 1.2,
               "note": "a closed kraft carton 300 x 200 x 150 mm with a white tape strip 50 mm wide along the middle "
                       "of its top, set down on the belt's centre line"},
}

# drawn mounting skids on the robot's floor plate: left out, so that
# the bay is empty in every survey picture; the region is the plate's footprint above its top face
BAY_FIXTURES = {("station", "M_graphite")}
BAY_PLATE = ((-0.42, 0.34), 0.42, (0.0105, 0.6))

TAPE_COLOURS = {"set_down": (0.95, 0.80, 0.05, 1.0), "indexing": (0.10, 0.35, 0.90, 1.0), "scan": (0.85, 0.08, 0.08, 1.0)}


def tape_marks(tr) -> list:
    """[(kind, y, (centre, half))]: the tape strips of the line marks on the far rail's top and the near side's top
    (the near guide outside the work window, the lip inside it), as installed: marked on the conveyor's drawing and
    placed with the conveyor (each strip turned with it, ``tr.rot``); y is the line's place on the centre line."""
    from .truth import drawing_truth
    dt = drawing_truth(tr)
    W = float(tr.data["station"]["work_window_half"])
    fc, fh = dt.structure_box("belt_rail_far")
    gc, gh = dt.structure_box("belt_rail_near_up")
    lc, lh = dt.structure_box("belt_lip_near_up")
    w = REFERENCES["tape"]["width_m"] / 2
    out = []
    dl = tr.data["lines"]
    lines = [("set_down", y, yi) for y, yi in zip(dl["set_down_y"], tr.lines["set_down_y"])] + \
            [("indexing", y, yi) for y, yi in zip(dl["indexing_zone_y"], tr.lines["indexing_zone_y"])] + \
            [("scan", float(dl["scan_y"]), float(tr.lines["scan_y"]))]
    for kind, y, yi in lines:
        out.append((kind, float(yi), (tr.move([fc[0], y, fc[2] + fh[2] + 0.0003]), [fh[0] + 0.0005, w, 0.0003])))
        near = (lc, lh) if abs(y) < W else (gc, gh)
        out.append((kind, float(yi), (tr.move([near[0][0], y, near[0][2] + near[1][2] + 0.0003]),
                                      [near[1][0] + 0.0005, w, 0.0003])))
    return out


# the keys of the station's look rule this survey moves: the conveyor (by its placement) and the infeed camera's
# mount (by that camera's installed position error); a key the rule gives and this survey does not know is refused
MOVED_KEYS = ("conveyor", "mount:infeed")


def look_rule():
    """The station's look rule (``msstation.look_motion``, its package beside this one): which drawn parts of the
    render set move with which body under an installation. The survey reads that one table and rule."""
    try:
        from msstation import look_motion
    except ImportError:
        parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if not os.path.isfile(os.path.join(parent, "msstation", "look_motion.py")):
            raise RuntimeError("the station's package (msstation) must stand beside this one: its look rule says "
                               "which drawn parts move with the installation")
        sys.path.append(parent)
        from msstation import look_motion
    return look_motion


def installed_motions(tr) -> dict:
    """{key: (R, pivot, d)} of the bodies the installation moves, keyed as the station's look rule keys them: a point
    p of the drawing stands at pivot + R (p - pivot) + d. "conveyor": the conveyor's placement about its own centre
    (``truth.conveyor_motion``); "mount:infeed": the infeed camera's installed position error (R the identity). A body
    that stands as drawn is left out."""
    from .truth import conveyor_motion
    out = {}
    R, _mv, pivot, d = conveyor_motion(tr.data["station"], tr.conveyor)
    if np.any(np.asarray(d) != 0.0) or not np.array_equal(R, np.eye(3)):
        out["conveyor"] = (np.asarray(R, float), np.asarray(pivot, float), np.asarray(d, float))
    d_inf = (tr.installation.get("infeed") or {}).get("d_pos_m") if tr.mount_moves else None
    if d_inf is not None and any(float(x) != 0.0 for x in d_inf):
        out["mount:infeed"] = (np.eye(3), np.zeros(3), np.asarray(d_inf, float))
    return out


def installed_parts(tr, meta, z, plan=None) -> dict:
    """{material index: (V, N, UV, F)} of the render set with the station as installed: the station's look rule
    (``look_rule().static_plan``: the conveyor's classes whole, the station's table of the conveyor's pieces in other
    classes, every triangle on the conveyor's parts or on the infeed camera's mount or hanging from it) applied with
    this truth's motions (``installed_motions``). A material whose parts all stand still keeps its arrays; a material
    moved whole is moved with its normals; a material of moving and still parts gets a copy of the vertices of each
    moving part (the still triangles keep theirs), its triangles in their order, unused vertices dropped. ``z``: the
    static set's arrays V, N, UV, I; ``plan``: the rule's plan when the caller has it."""
    if plan is None:
        plan = look_rule().static_plan(meta, {"V": z["V"], "I": z["I"]})
    unknown = sorted(set(k for _i, _m, k in plan if k is not None) - set(MOVED_KEYS))
    if unknown:
        raise ValueError("the station's look rule moves parts this survey does not move: %s" % ", ".join(unknown))
    motions = installed_motions(tr)
    parts = {}
    for mi, mask, key in plan:
        parts.setdefault(mi, []).append((mask, key))
    out = {}
    for mi, ps in parts.items():
        m = meta["materials"][mi]
        v0, vc, i0, ic = m["vofs"], m["vcnt"], m["iofs"], m["icnt"]
        V = np.asarray(z["V"][v0:v0 + vc], np.float64)
        N = np.asarray(z["N"][v0:v0 + vc], np.float64)
        UV = np.asarray(z["UV"][v0:v0 + vc], np.float64)
        F = np.asarray(z["I"][i0:i0 + ic], np.int64).reshape(-1, 3)
        moving = [(mask, key) for mask, key in ps if key in motions]
        if not moving:
            out[mi] = (V, N, UV, F)
            continue
        if len(ps) == 1 and ps[0][0] is None:
            R, c, d = motions[ps[0][1]]
            out[mi] = ((V - c) @ R.T + c + d, N @ R.T, UV, F)
            continue
        Vs, Ns, UVs, F2, n = [V], [N], [UV], F.copy(), len(V)
        for mask, key in moving:
            R, c, d = motions[key]
            sel = np.ones(len(F), bool) if mask is None else np.asarray(mask, bool)
            used = np.unique(F[sel])
            remap = np.full(len(V), -1, np.int64)
            remap[used] = n + np.arange(len(used))
            Vs.append((V[used] - c) @ R.T + c + d)
            Ns.append(N[used] @ R.T)
            UVs.append(UV[used])
            F2[sel] = remap[F[sel]]
            n += len(used)
        V2, N2, UV2 = np.concatenate(Vs), np.concatenate(Ns), np.concatenate(UVs)
        keep = np.unique(F2)
        remap = np.full(len(V2), -1, np.int64)
        remap[keep] = np.arange(len(keep))
        out[mi] = (V2[keep], N2[keep], UV2[keep], remap[F2])
    return out


def _class_gain(look, cls):
    g = ((look or {}).get("static", {}).get("classes", {}).get(cls, {}) or {}).get("gain", 1.0)
    g = np.broadcast_to(np.asarray(g, float), (3,))
    return g


class SurveyScene(object):
    def __init__(self, render_dir, tr, look=None, max_size=(1600, 1200), hide_classes=("luminaire",)):
        self.tr = tr
        meta = json.load(open(os.path.join(render_dir, "static.json")))
        z = np.load(os.path.join(render_dir, "static.npz"))
        parts = installed_parts(tr, meta, {k: z[k] for k in ("V", "N", "UV", "I")})
        tex, tofs, tw, th = z["tex"], z["tex_ofs"], z["tex_w"], z["tex_h"]
        spec = mujoco.MjSpec()
        spec.compiler.degree = False
        spec.visual.global_.offwidth, spec.visual.global_.offheight = int(max_size[0]), int(max_size[1])
        spec.visual.quality.shadowsize = 4096
        spec.visual.headlight.ambient = [0.32, 0.32, 0.32]
        spec.visual.headlight.diffuse = [0.25, 0.25, 0.25]
        spec.visual.headlight.specular = [0.05, 0.05, 0.05]
        spec.visual.map.znear = 0.002
        spec.visual.map.zfar = 30.0
        spec.stat.extent = 10.0
        w = spec.worldbody
        made_tex = {}
        for k, m in enumerate(meta["materials"]):
            if m["icnt"] == 0 or m["cls"] in hide_classes or m["name"] == "proc_backdrop":
                continue
            V, N, UV, faces = parts[k]
            mesh = spec.add_mesh(name="m%d" % k)
            mesh.uservert = V.ravel().tolist()
            mesh.usernormal = N.ravel().tolist()
            uv = UV.copy()
            uv[:, 1] = 1.0 - uv[:, 1]
            mesh.usertexcoord = uv.ravel().tolist()
            if (m["cls"], m["name"]) in BAY_FIXTURES:
                # the mounting skids on the floor plate: the bay is empty for the survey
                tri = V[faces]
                inside = np.all((tri[..., 0] > BAY_PLATE[0][0]) & (tri[..., 0] < BAY_PLATE[0][1]) &
                                (np.abs(tri[..., 1]) < BAY_PLATE[1]) & (tri[..., 2] > BAY_PLATE[2][0]) &
                                (tri[..., 2] < BAY_PLATE[2][1]), axis=1)
                faces = faces[~inside]
                if not len(faces):
                    continue
            mesh.userface = faces.ravel().tolist()
            mesh.inertia = mujoco.mjtMeshInertia.mjMESH_INERTIA_SHELL
            mat = spec.add_material(name="mat%d" % k)
            gain = _class_gain(look, m["cls"])
            rgba = np.asarray(m["rgba"], float)
            if m["tex"] >= 0:
                t = int(m["tex"])
                if t not in made_tex:
                    a, ww, hh = int(tofs[t]), int(tw[t]), int(th[t])
                    img = tex[a:a + ww * hh * 3].reshape(hh, ww, 3)
                    tt = spec.add_texture(name="t%d" % t, type=mujoco.mjtTexture.mjTEXTURE_2D, width=ww, height=hh,
                                          nchannel=3)
                    tt.data = np.ascontiguousarray(img).tobytes()
                    made_tex[t] = "t%d" % t
                mat.textures[int(mujoco.mjtTextureRole.mjTEXROLE_RGB)] = made_tex[t]
            col = np.clip(rgba[:3] * np.minimum(gain, 2.5) ** 0.5, 0, 1)
            mat.rgba = [float(col[0]), float(col[1]), float(col[2]), float(rgba[3] if m.get("blend") is None
                                                                            else max(0.35, rgba[3]))]
            mat.specular = 0.25 if float(m.get("metallic", 0.0)) > 0.5 else 0.1
            mat.shininess = float(max(0.05, 1.0 - float(m.get("roughness", 0.8))))
            mat.reflectance = 0.0
            if float(m.get("emissive", 0.0)) > 0:
                mat.emission = 0.6
            w.add_geom(name="g%d" % k, type=mujoco.mjtGeom.mjGEOM_MESH, meshname="m%d" % k, material="mat%d" % k,
                       contype=0, conaffinity=0, group=0, mass=0)
        self._add_station_extras(spec)
        self._add_references(spec)
        w.add_light(name="sun", type=int(mujoco.mjtLightType.mjLIGHT_DIRECTIONAL), pos=[0.5, -0.5, 6.0], dir=[-0.2, 0.25, -1.0],
                    diffuse=[0.45, 0.45, 0.43], specular=[0.1, 0.1, 0.1], castshadow=True)
        w.add_light(name="bar_a", type=int(mujoco.mjtLightType.mjLIGHT_SPOT), pos=[0.39, -0.6, 2.35], dir=[0, 0, -1], diffuse=[0.35, 0.35, 0.34],
                    specular=[0.05, 0.05, 0.05], castshadow=False, cutoff=70, exponent=2)
        w.add_light(name="bar_b", type=int(mujoco.mjtLightType.mjLIGHT_SPOT), pos=[0.39, 0.4, 2.35], dir=[0, 0, -1], diffuse=[0.35, 0.35, 0.34],
                    specular=[0.05, 0.05, 0.05], castshadow=False, cutoff=70, exponent=2)
        b = w.add_body(name="shot_rig")
        b.add_camera(name="shot", pos=[0, 0, 3], quat=[1, 0, 0, 0], fovy=45)
        self.model = spec.compile()
        self.data = mujoco.MjData(self.model)
        self._cam = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_CAMERA, "shot")
        self._mocap = {n: int(self.model.body_mocapid[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_BODY, n)])
                       for n in ("board", "carton")}
        self.place_board(None)
        self.place_carton(None)
        self._renderers = {}

    # ---------------------------------------------------------------- scene parts
    def _add_station_extras(self, spec):
        """The head camera's station bracket (its housing and its rod), drawn as dark anodised boxes."""
        w = spec.worldbody
        mat = spec.add_material(name="anod")
        mat.rgba = [0.08, 0.08, 0.09, 1.0]
        mat.specular, mat.shininess = 0.3, 0.5
        for n, c, h in self.tr.boxes:
            if n.startswith("head_camera"):
                w.add_geom(name="x_" + n, type=mujoco.mjtGeom.mjGEOM_BOX, pos=list(c), size=list(h), material="anod",
                           contype=0, conaffinity=0, group=0, mass=0)
        cam_T = self.tr.cameras["head"]["drawing"]["T_S_cam"]
        p = np.asarray(cam_T)[:3, 3]
        w.add_geom(name="x_head_window", type=mujoco.mjtGeom.mjGEOM_SPHERE, pos=(p + 0.0).tolist(), size=[0.012],
                   rgba=[0.02, 0.02, 0.03, 1], contype=0, conaffinity=0, group=0, mass=0)

    def _add_references(self, spec):
        w = spec.worldbody
        S = REFERENCES["staff"]
        a = S["section_m"] / 2
        plate_top = REFERENCES["datum_mark"]["plate_thickness_m"]
        n_band = int(round(S["length_m"] / S["band_m"]))
        for i in range(n_band):
            z0 = plate_top + i * S["band_m"]
            col = [0.93, 0.93, 0.9, 1] if i % 2 == 0 else [0.05, 0.05, 0.05, 1]
            w.add_geom(name="staff_%d" % i, type=mujoco.mjtGeom.mjGEOM_BOX, pos=[0, 0, z0 + S["band_m"] / 2],
                       size=[a, a, S["band_m"] / 2], rgba=col, contype=0, conaffinity=0, group=0, mass=0)
        for k in (1, 2):
            zc = plate_top + k * 1.0 - (0.01 if k == 2 else 0.0)
            w.add_geom(name="staff_red_%d" % k, type=mujoco.mjtGeom.mjGEOM_BOX, pos=[0, 0, zc],
                       size=[a + 0.0006, a + 0.0006, 0.01], rgba=[0.85, 0.05, 0.05, 1], contype=0, conaffinity=0,
                       group=0, mass=0)
        r = REFERENCES["datum_mark"]["radius_m"]
        w.add_geom(name="datum_disc", type=mujoco.mjtGeom.mjGEOM_CYLINDER, pos=[0, 0, plate_top + 0.0002],
                   size=[r, 0.0002], rgba=[0.03, 0.03, 0.03, 1], contype=0, conaffinity=0, group=0, mass=0)
        for k, (hx, hy) in enumerate(((r * 1.6, 0.0015), (0.0015, r * 1.6))):
            w.add_geom(name="datum_cross_%d" % k, type=mujoco.mjtGeom.mjGEOM_BOX, pos=[0, 0, plate_top + 0.0005],
                       size=[hx, hy, 0.0002], rgba=[0.97, 0.97, 0.97, 1], contype=0, conaffinity=0, group=0, mass=0)
        q = np.zeros(4)
        mujoco.mju_mat2Quat(q, self.tr.rot("belt_rail_far").reshape(9))
        for i, (kind, y, (c, h)) in enumerate(tape_marks(self.tr)):
            w.add_geom(name="tape_%d" % i, type=mujoco.mjtGeom.mjGEOM_BOX, pos=list(c), size=list(h),
                       quat=q.tolist(), rgba=list(TAPE_COLOURS[kind]), contype=0, conaffinity=0, group=0, mass=0)
        # the target board (a mocap body; its frame: centre of its bottom face, x along the long side)
        B = REFERENCES["board"]
        bb = w.add_body(name="board", mocap=True, pos=[0, 0, -5])
        bx, by = B["size_m"][0] / 2, B["size_m"][1] / 2
        t = B["thickness_m"]
        bb.add_geom(name="board_base", type=mujoco.mjtGeom.mjGEOM_BOX, pos=[0, 0, t / 2], size=[bx, by, t / 2],
                    rgba=[0.96, 0.96, 0.94, 1], contype=0, conaffinity=0, group=0, mass=0)
        sq = B["square_m"]
        nx, ny = B["squares"]
        for i in range(nx):
            for j in range(ny):
                if (i + j) % 2:
                    continue
                cxs, cys = -bx + (i + 0.5) * sq, -by + (j + 0.5) * sq
                bb.add_geom(name="board_sq_%d_%d" % (i, j), type=mujoco.mjtGeom.mjGEOM_BOX, pos=[cxs, cys, t + 0.0002],
                            size=[sq / 2, sq / 2, 0.0002], rgba=[0.03, 0.03, 0.03, 1], contype=0, conaffinity=0,
                            group=0, mass=0)
        C = REFERENCES["carton"]
        cb = w.add_body(name="carton", mocap=True, pos=[0, 0, -5])
        cx_, cy_, cz_ = (v / 2 for v in C["size_m"])
        cb.add_geom(name="carton_box", type=mujoco.mjtGeom.mjGEOM_BOX, pos=[0, 0, cz_], size=[cx_, cy_, cz_],
                    rgba=[0.62, 0.45, 0.28, 1], contype=0, conaffinity=0, group=0, mass=0)
        cb.add_geom(name="carton_tape", type=mujoco.mjtGeom.mjGEOM_BOX, pos=[0, 0, 2 * cz_ + 0.0003],
                    size=[cx_ + 0.0003, 0.025, 0.0003], rgba=[0.95, 0.95, 0.93, 1], contype=0, conaffinity=0,
                    group=0, mass=0)

    # ---------------------------------------------------------------- placing
    def _place(self, name, pose):
        k = self._mocap[name]
        if pose is None:
            self.data.mocap_pos[k] = [0.0, 0.0, -5.0]
            self.data.mocap_quat[k] = [1.0, 0.0, 0.0, 0.0]
            return
        x, y, z, yaw = (float(v) for v in pose)
        self.data.mocap_pos[k] = [x, y, z]
        self.data.mocap_quat[k] = [math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]

    def place_board(self, pose):
        """pose: (x, y, z of its bottom face's centre, yaw) or None (away)."""
        self._place("board", pose)

    def place_carton(self, pose):
        self._place("carton", pose)

    # ---------------------------------------------------------------- shots
    def shot(self, pos, R_cv, fovy_deg, width, height, depth=False):
        """(rgb uint8 H x W x 3, depth planar metres or None) through a pinhole at ``pos`` with OpenCV axes ``R_cv``
        (columns: x right, y down, z forward, in S), vertical field ``fovy_deg``, principal point at the centre."""
        m, d = self.model, self.data
        R_mj = np.asarray(R_cv, float) @ np.diag([1.0, -1.0, -1.0])
        q = np.zeros(4)
        mujoco.mju_mat2Quat(q, R_mj.reshape(9))
        m.cam_pos[self._cam] = np.asarray(pos, float)
        m.cam_quat[self._cam] = q
        m.cam_fovy[self._cam] = float(fovy_deg)
        mujoco.mj_forward(m, d)
        key = (int(width), int(height))
        r = self._renderers.get(key)
        if r is None:
            r = self._renderers[key] = mujoco.Renderer(m, height=int(height), width=int(width))
        r.disable_depth_rendering()
        r.update_scene(d, camera=self._cam)
        rgb = r.render().copy()
        dep = None
        if depth:
            r.enable_depth_rendering()
            r.update_scene(d, camera=self._cam)
            dep = r.render().copy()
            r.disable_depth_rendering()
        return rgb, dep

    def close(self):
        for r in self._renderers.values():
            try:
                r.close()
            except Exception:  # noqa: BLE001
                pass
        self._renderers = {}
