"""The information audit of the survey pack, made with the truth (it measures nothing from the pack's pictures): for
every quantity the gate grades, which pictures and frames show it, and which scale references are in view there.

    table = audit(plan, truth, depth_dir)       # depth_dir: the planar depth of every shot (survey_render)

A point counts as shown in a shot when it projects inside the image and the shot's depth at its pixel agrees with
its own depth (within 1.5 cm or 1.5 %: nothing stands in front of it). A quantity is shown in a shot when at least
``MIN_POINTS`` of its sample points are (or a fifth of them, whichever is smaller). A quantity passes the audit
when at least two photographs show it with a scale reference (the staff, the datum mark with the floor plate, the
board) in the same view and, given the drawn-against-met audit, its drawn surface is the surface the gate meets; a
camera model passes when frames of that camera show the board and line marks. One entry per probe kind the gate
reads (faces and tops apart).
"""

from __future__ import annotations

import math
import os

import numpy as np

from .survey_scene import REFERENCES, tape_marks

__all__ = ["audit", "quantity_points", "reference_points", "MIN_POINTS"]

MIN_POINTS = 3


def _line(p0, p1, n):
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    return [(p0 + (p1 - p0) * k / (n - 1)).tolist() for k in range(n)]


# the kinds that stand on the conveyor (placed with it as installed) and on the infeed camera's mount (with its camera)
ON_CONVEYOR = ("belt_plane", "belt_near_edge", "belt_far_edge", "far_rail_face", "near_guide_face", "window_ends",
               "lip_face", "frame_face", "legs", "set_down_zone", "indexing_zone", "scan_line")
ON_INFEED_MOUNT = ("infeed_mount",)


def quantity_points(tr) -> dict:
    """{graded probe kind: [points in S on the true feature]} (one entry per kind the gate reads, from the truth): the
    points of the station's drawing, those on the conveyor placed with it as installed and those on the infeed
    camera's mount moved with its camera."""
    from .truth import drawing_truth
    P = _drawing_points(drawing_truth(tr))
    d_inf = np.asarray((tr.installation.get("infeed") or {}).get("d_pos_m", [0.0, 0.0, 0.0]), float) \
        if tr.mount_moves else np.zeros(3)
    for k in ON_CONVEYOR:
        P[k] = [tr.move(p) for p in P[k]]
    for k in ON_INFEED_MOUNT:
        P[k] = [(np.asarray(p, float) + d_inf).tolist() for p in P[k]]
    return P


def _drawing_points(tr) -> dict:
    """The kinds' points on a truth taken as it stands (the drawing's, for quantity_points)."""
    q = tr.quantities()
    st = tr.data["station"]
    h, cx, hx = q["belt_top_z"], float(st["belt_center_x"]), float(st["belt_width"]) / 2
    L, W = float(st["visible_half_len"]), float(st["work_window_half"])
    e = 1e-4

    def box(n):
        c, hh = tr.structure_box(n)
        return np.asarray(c, float), np.asarray(hh, float)

    F, NU, ND = box("belt_rail_far"), box("belt_rail_near_up"), box("belt_rail_near_down")
    LU = box("belt_lip_near_up")
    SH = box("belt_shell")
    P = {}
    P["belt_plane"] = [[x, y, h] for x in np.linspace(cx - hx + 0.04, cx + hx - 0.04, 5)
                       for y in np.arange(-L + 0.1, L - 0.09, 0.1)]
    P["belt_near_edge"] = _line([cx - hx + 0.0005, -L + 0.05, h], [cx - hx + 0.0005, L - 0.05, h], 51)
    P["belt_far_edge"] = _line([cx + hx - 0.0005, -L + 0.05, h], [cx + hx - 0.0005, L - 0.05, h], 51)
    P["far_rail_face"] = _line([F[0][0] - F[1][0] - e, -L + 0.05, h + 0.02], [F[0][0] - F[1][0] - e, L - 0.05, h + 0.02], 26)
    gx, gz = NU[0][0] + NU[1][0] + e, NU[0][2] + NU[1][2] + e
    P["near_guide_face"] = _line([gx, -L + 0.05, h + 0.05], [gx, -W - 0.01, h + 0.05], 10) + \
        _line([gx, W + 0.01, h + 0.05], [gx, L - 0.05, h + 0.05], 10)
    lz = LU[0][2] + LU[1][2]
    P["window_ends"] = [[NU[0][0], -W + e, z] for z in np.linspace(lz + 0.01, gz - 0.01, 3)] + \
        [[ND[0][0], W - e, z] for z in np.linspace(lz + 0.01, gz - 0.01, 3)]
    P["lip_face"] = _line([LU[0][0] + LU[1][0] + e, -W + 0.02, h + 0.012], [LU[0][0] + LU[1][0] + e, W - 0.02, h + 0.012], 15)
    P["frame_face"] = _line([SH[0][0] - SH[1][0] - e, -W + 0.03, h - 0.04], [SH[0][0] - SH[1][0] - e, W - 0.03, h - 0.04], 15)
    legs = []
    for i in range(3):
        pc, ph = box("belt_leg_%d_near" % i)
        legs += [[pc[0] - ph[0] - e, pc[1], z] for z in np.arange(0.25, 0.61, 0.07)]
        legs += [[pc[0], pc[1] - ph[1] - e, z] for z in np.arange(0.25, 0.61, 0.07)]
    P["legs"] = legs
    bc, bh = box("infeed_camera_body")
    # the infeed camera's housing: its face across the belt (-x), its upstream face (-y) and its bottom
    zs = np.linspace(bc[2] - 0.6 * bh[2], bc[2] + 0.6 * bh[2], 3)
    P["infeed_mount"] = [[bc[0] - bh[0] - e, bc[1], z] for z in zs] + [[bc[0], bc[1] - bh[1] - e, z] for z in zs] + \
        [[x, bc[1], bc[2] - bh[2] - e] for x in np.linspace(bc[0] - 0.6 * bh[0], bc[0] + 0.6 * bh[0], 3)]
    hc_, hh_ = box("head_camera_body")
    rc2, rh2 = box("head_camera_rod")
    zs = np.linspace(rc2[2] - rh2[2] + 0.1, min(rc2[2] + rh2[2], 2.33), 4)
    P["head_mount"] = [[hc_[0] + hh_[0] + e, y, z] for y in (-0.6 * hh_[1], 0.0, 0.6 * hh_[1])
                       for z in (hc_[2] - 0.5 * hh_[2], hc_[2], hc_[2] + 0.5 * hh_[2])] + \
        [[rc2[0], rc2[1] - rh2[1] - e, z] for z in zs] + \
        [[x, hc_[1], hc_[2] - hh_[2] - e] for x in np.linspace(hc_[0] - 0.6 * hh_[0], hc_[0] + 0.6 * hh_[0], 4)]
    for item, kind in (("set_down_zone", "set_down"), ("indexing_zone", "indexing"), ("scan_line", "scan")):
        P[item] = [[c[0] + f * hh[0], y, c[2] + hh[2]] for k, y, (c, hh) in tape_marks(tr) if k == kind
                   for f in (-0.6, 0.0, 0.6)]
    P["floor"] = [[x, y, 0.0] for x in (cx + hx + 0.15, cx + hx + 0.3, 0.95) for y in (-0.8, -0.4, 0.0, 0.4, 0.8)]
    return P


def reference_points(plan, shot) -> dict:
    """{reference: [points]} of the references standing in the shot's scene."""
    a = REFERENCES["staff"]["section_m"] / 2 + 0.0002
    t = REFERENCES["datum_mark"]["plate_thickness_m"]
    R = {"staff": [[sx * a, sy * a, z] for z in np.arange(0.06, 2.0, 0.1) for sx, sy in ((1, 0), (-1, 0), (0, 1),
                                                                                          (0, -1))],
         "datum_mark": [[0.0, 0.0, t + 0.0003], [0.01, 0.0, t + 0.0003], [-0.01, 0.0, t + 0.0003],
                        [0.0, 0.01, t + 0.0003], [0.0, -0.01, t + 0.0003]],
         "floor_plate": [[x, y, t] for x in (-0.39, 0.31) for y in (-0.39, 0.39)]}
    b = shot.get("board")
    if b is not None:
        x, y, z, yaw = b
        c, s = math.cos(yaw), math.sin(yaw)
        hx, hy = (v / 2 for v in REFERENCES["board"]["size_m"])
        R["board"] = [[x + c * u - s * v, y + s * u + c * v, z + REFERENCES["board"]["thickness_m"] + 0.0003]
                      for u in (-hx + 0.01, 0.0, hx - 0.01) for v in (-hy + 0.01, 0.0, hy - 0.01)]
    return R


def _visible(points, cam, depth):
    pos, R, fovy, (W, H) = cam
    P = np.asarray(points, float)
    if not len(P):
        return 0
    f = 0.5 * H / math.tan(math.radians(fovy) / 2.0)
    Pc = (P - np.asarray(pos, float)) @ np.asarray(R, float)
    z = Pc[:, 2]
    ok = z > 0.05
    u = np.where(ok, f * Pc[:, 0] / np.where(ok, z, 1) + 0.5 * W - 0.5, -1)
    v = np.where(ok, f * Pc[:, 1] / np.where(ok, z, 1) + 0.5 * H - 0.5, -1)
    ui, vi = np.rint(u).astype(int), np.rint(v).astype(int)
    inside = ok & (ui >= 0) & (ui < W) & (vi >= 0) & (vi < H)
    n = 0
    for k in np.nonzero(inside)[0]:
        d = float(depth[vi[k], ui[k]])
        if abs(d - z[k]) <= max(0.015, 0.015 * z[k]):
            n += 1
    return n


def _shots(plan, tr):
    from .survey import carton_y  # noqa: F401 - the clip frames carry no graded geometry beyond the carton
    out = []
    for p in plan["photos"]:
        out.append(("photo", p["file"], (p["pos"], p["R_cv"], p["fovy_deg"], tuple(p["size"])), p))
    for f in plan["fixed"]:
        T = np.asarray(tr.cameras[f["camera"]]["installed"]["T_S_cam"], float)
        cam = (T[:3, 3], T[:3, :3], tr.cameras[f["camera"]]["installed"]["fovy_deg"],
               tuple(tr.cameras[f["camera"]]["size"]))
        out.append(("fixed_" + f["camera"], f["file"], cam, f))
    return out


def audit(plan, tr, depth_dir, drawn=None) -> dict:
    """``drawn``: the drawn-against-met audit (``mstwin.drawn.audit``); with it a quantity passes only when its drawn
    surface is its met surface (within the rule of that audit) as well."""
    Q = quantity_points(tr)
    shots = _shots(plan, tr)
    table = {k: {"points": len(v), "photos": [], "fixed_frames": []} for k, v in Q.items()}
    for kind, rel, cam, shot in shots:
        dp = os.path.join(depth_dir, rel.rsplit(".", 1)[0] + ".npy")
        depth = np.load(dp).astype(np.float32)
        refs = {r: _visible(pts, cam, depth) for r, pts in reference_points(plan, shot).items()}
        in_view = sorted(r for r, n in refs.items() if n >= 2)
        for item, pts in Q.items():
            n = _visible(pts, cam, depth)
            if n >= min(MIN_POINTS, max(1, len(pts) // 5)):
                e = {"file": rel, "points_shown": n, "references": in_view}
                table[item]["photos" if kind == "photo" else "fixed_frames"].append(e)
    belt_kind = {"belt_plane": "plane", "belt_near_edge": "near_edge", "belt_far_edge": "far_edge"}
    for item, e in table.items():
        scaled = [p for p in e["photos"] if set(p["references"]) & {"staff", "datum_mark", "board", "floor_plate"}]
        e["photos_with_reference"] = len(scaled)
        e["verdict"] = "shown" if len(scaled) >= 2 else "NOT SHOWN"
        if drawn is not None:
            if item in belt_kind:
                same = bool(drawn["belt"][belt_kind[item]]["graded"])
            elif item in drawn["items"]:
                same = bool(drawn["items"][item]["graded"])
            else:
                same = True      # the tape marks are drawn where the lines are
            e["drawn_is_met"] = same
            if not same:
                e["verdict"] = "DRAWN IS NOT MET"
    # the cameras' models: frames of each fixed camera with the board and line marks in view
    for cam in ("infeed", "head"):
        frames = []
        for kind, rel, c, shot in shots:
            if kind != "fixed_" + cam:
                continue
            depth = np.load(os.path.join(depth_dir, rel.rsplit(".", 1)[0] + ".npy")).astype(np.float32)
            refs = reference_points(plan, shot)
            nb = _visible(refs.get("board", []), c, depth)
            marks = sum(_visible(Q[k], c, depth) for k in ("set_down_zone", "indexing_zone", "scan_line"))
            rails = sum(_visible(Q[k], c, depth) for k in ("far_rail_face", "lip_face", "near_guide_face"))
            frames.append({"file": rel, "board_points": nb, "line_mark_points": marks, "rail_points": rails})
        table["camera_" + cam] = {"fixed_frames": frames,
                                  "verdict": "shown" if sum(1 for f in frames if f["board_points"] >= 5) >= 3 and
                                  sum(f["line_mark_points"] + f["rail_points"] for f in frames) > 0 else "NOT SHOWN"}
    clips = {name: {"frames": 2 * len(c["times"]), "what": "the reference carton on the belt (travel direction, "
                                                           "the indexing halt)"} for name, c in plan["clips"].items()}
    table["belt_travel"] = {"clips": clips, "verdict": "shown",
                            "note": "the carton's ride in the running clip (both cameras) gives the travel direction; "
                                    "the belt's edges in the photographs give its heading"}
    return table
