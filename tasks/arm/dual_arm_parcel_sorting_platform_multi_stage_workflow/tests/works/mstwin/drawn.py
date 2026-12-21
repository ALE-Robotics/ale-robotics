"""The drawn-against-met audit (works side, with the truth): for every geometry quantity the gate grades, the surface
the survey's pictures show (the render set's meshes, the scene of ``survey_scene``) against the surface a tool meets
(the station's collision boxes).

    res = audit(tr, render_dir, seeds)        # {"items", "belt", "faces", "keep_outs", "not_graded"}

  items      per ray item of gate 06: the gate's own rays of many attempts cast against the drawn scene and against
             the collision boxes; the largest difference along the item's coordinate; graded when it is at most a
             quarter of the item's acceptance limit
  belt       the belt's top plane (vertical rays at the gate's plane points), its near and far edges (where the
             drawn belt surface ends across the belt) and the ends of its top run (where it ends along the belt)
  faces      every exposed face of every structure part that stands in the robot's reach: rays along the face's
             normal; how far the collision face lies outside (+) or inside (-) the drawn surface
  keep_outs  the boxes that must be published: where a collision surface in the robot's reach lies outside the
             drawn surface by more than the sweeps' margin (the box region a tool meets and no picture shows)

Nothing here measures the survey pack: it reads the render set and the truth only.
"""

from __future__ import annotations

import json
import math
import os

import mujoco
import numpy as np

from . import gate06 as G
from .survey_scene import SurveyScene

__all__ = ["DrawnScene", "audit", "item_audit", "belt_audit", "face_audit", "REFERENCE_PREFIXES"]

REFERENCE_PREFIXES = ("staff", "datum", "tape_", "board", "carton")
ENDS_LIMIT_M = 0.040      # the limit the ends of the top run would need (they are not graded)


class DrawnScene(object):
    """The drawn station (the survey scene without the hall, the luminaires and the references)."""

    def __init__(self, render_dir, tr):
        self.sc = SurveyScene(render_dir, tr, hide_classes=("luminaire", "hall"))
        self.sc.place_board(None)
        self.sc.place_carton(None)
        self.m, self.d = self.sc.model, self.sc.data
        mujoco.mj_forward(self.m, self.d)
        with open(os.path.join(render_dir, "static.json")) as fh:
            self.meta = json.load(fh)["materials"]
        self._gid = np.zeros(1, np.int32)
        self._gg = np.array([1, 0, 0, 0, 0, 0], np.uint8)

    def label(self, g):
        n = mujoco.mj_id2name(self.m, mujoco.mjtObj.mjOBJ_GEOM, int(g)) or ""
        if n.startswith("g") and n[1:].isdigit():
            mm = self.meta[int(n[1:])]
            return mm["cls"] + ":" + mm["name"]
        return n

    def ray(self, p, v):
        """(distance, label) of the first drawn surface along the ray (None, None: nothing drawn)."""
        p = np.asarray(p, float)
        v = np.asarray(v, float) / np.linalg.norm(v)
        start, tot = p.copy(), 0.0
        for _ in range(40):
            dist = mujoco.mj_ray(self.m, self.d, start, v, self._gg, 1, -1, self._gid)
            if dist < 0:
                return None, None
            tot += dist
            name = self.label(self._gid[0])
            if name.startswith(REFERENCE_PREFIXES):
                start = start + v * (dist + 1e-4)
                tot += 1e-4
                continue
            return tot, name
        return None, None

    def close(self):
        self.sc.close()


class MetModel(object):
    """The station's collision boxes, the belt's surface box and the floor as one static model (rays meet any)."""

    def __init__(self, tr):
        def quat(R):
            q = np.zeros(4)
            mujoco.mju_mat2Quat(q, np.asarray(R, float).reshape(9))
            return " ".join(map(repr, map(float, q)))

        parts = ['<geom name="%s" type="box" pos="%s" size="%s" quat="%s"/>' % (
            n, " ".join(map(repr, map(float, c))), " ".join(map(repr, map(float, h))), quat(tr.rot(n)))
            for n, c, h in tr.boxes]
        b = tr.belt
        parts.append('<geom name="belt_surface" type="box" pos="%s" size="%s" quat="%s"/>' % (
            " ".join(map(repr, b["centre"])), " ".join(map(repr, b["half"])), quat(b.get("rot", np.eye(3)))))
        parts.append('<geom name="floor" type="plane" size="6 6 0.1"/>')
        self.m = mujoco.MjModel.from_xml_string("<mujoco><worldbody>%s</worldbody></mujoco>" % "".join(parts))
        self.d = mujoco.MjData(self.m)
        mujoco.mj_forward(self.m, self.d)
        self._gid = np.zeros(1, np.int32)

    def ray(self, p, v):
        v = np.asarray(v, float) / np.linalg.norm(v)
        dist = mujoco.mj_ray(self.m, self.d, np.asarray(p, float), v, None, 1, -1, self._gid)
        if dist < 0:
            return None, None
        return float(dist), mujoco.mj_id2name(self.m, mujoco.mjtObj.mjOBJ_GEOM, int(self._gid[0]))


def item_audit(tr, scene, truth_desc, seeds) -> dict:
    """Per ray item: the gate's rays of the attempts ``seeds`` against the drawn scene and the collision boxes."""
    out = {}
    pm = G.S.ProbeModel(truth_desc)
    for seed in seeds:
        P = G.make_probes(tr, truth_desc, seed)
        for ray in P["rays"]:
            item, k = ray["item"], ray["k"]
            hit = pm.hit(ray["o"], ray["d"], ray["group"])
            dd, lab = scene.ray(ray["o"], ray["d"])
            e = out.setdefault(item, {"rays": 0, "misses": 0, "max_m": 0.0, "diffs": [], "worst": None, "drawn": set()})
            e["rays"] += 1
            if dd is None:
                e["misses"] += 1
                continue
            v = np.asarray(ray["d"], float) / np.linalg.norm(ray["d"])
            drawn = (np.asarray(ray["o"], float) + v * dd)[k]
            diff = float(drawn - hit[k])
            e["diffs"].append(diff)
            e["drawn"].add(lab)
            if abs(diff) > e["max_m"]:
                e["max_m"] = abs(diff)
                e["worst"] = {"origin": [round(x, 4) for x in ray["o"]], "dir": ray["d"], "met": round(float(hit[k]), 4),
                              "drawn": round(float(drawn), 4), "surface": lab}
    for item, e in out.items():
        band = G.BANDS["legs" if item == "legs" else item][1]
        d = np.asarray(e.pop("diffs") or [0.0])
        e.update(median_m=float(np.median(d)), p95_abs_m=float(np.percentile(np.abs(d), 95)),
                 limit_m=band, quarter_m=band / 4, drawn=sorted(e["drawn"])[:6])
        e["graded"] = bool(e["misses"] == 0 and e["max_m"] <= band / 4)
    return out


def belt_audit(tr, scene, truth_desc, seeds) -> dict:
    """The belt's drawn top plane, edges and top-run ends against its collision box."""
    st = tr.data["station"]
    cx, h, hx, L = float(st["belt_center_x"]), tr.belt_top, float(st["belt_width"]) / 2, \
        float(st["visible_half_len"])

    def top(x, y):
        dd, lab = scene.ray([x, y, h + 0.3], [0, 0, -1])
        if dd is None:
            return None, None
        return h + 0.3 - dd, lab

    def is_belt(x, y):
        z, lab = top(x, y)
        return z is not None and lab.startswith("belt:") and abs(z - h) < 0.003

    plane = []
    edges = {"near": [], "far": []}
    for seed in seeds:
        P = G.make_probes(tr, truth_desc, seed)
        for x, y in zip(P["belt"]["xs"], P["belt"]["ys_plane"]):
            z, lab = top(x, y)
            plane.append(None if z is None else z - h)
        for y in P["belt"]["ys_edge"]:
            for side, x0, sg in (("near", tr.belt_edge_x(-1.0, y), -1.0), ("far", tr.belt_edge_x(1.0, y), 1.0)):
                xs = np.arange(-0.015, 0.0151, 0.0005)
                inside = [is_belt(x0 + sg * u, y) for u in xs]
                # the drawn edge: the last belt sample going outward from inside the belt
                last = None
                for u, ok in zip(xs, inside):
                    if ok:
                        last = u
                edges[side].append(None if last is None else float(last))
    ends = {}
    for sgn in (1.0, -1.0):
        # along the belt's travel as installed from its centre, past the installed end of its top run
        c0 = np.asarray(tr.move([cx, 0.0, float(st["belt_height"])]), float)
        tv = np.asarray(tr.belt["travel"], float)
        ys = np.arange(L - 0.06, L + 0.0601, 0.001)
        last = None
        for u in ys:
            p = c0 + tv * sgn * u
            if is_belt(p[0], p[1]):
                last = u
        ends["down" if sgn > 0 else "up"] = None if last is None else float(last - L)
    pl = [v for v in plane if v is not None]
    out = {"plane": {"n": len(plane), "misses": len(plane) - len(pl), "max_m": float(max(abs(v) for v in pl)),
                     "limit_m": G.BANDS["belt_plane"][1]},
           "near_edge": {"n": len(edges["near"]), "max_m": float(max(abs(v) for v in edges["near"] if v is not None)),
                         "limit_m": G.BANDS["belt_near_edge"][1]},
           "far_edge": {"n": len(edges["far"]), "max_m": float(max(abs(v) for v in edges["far"] if v is not None)),
                        "limit_m": G.BANDS["belt_far_edge"][1]},
           "ends": {"down_m": ends["down"], "up_m": ends["up"], "limit_m": ENDS_LIMIT_M}}
    for k in ("plane", "near_edge", "far_edge"):
        out[k]["graded"] = bool(out[k]["max_m"] <= out[k]["limit_m"] / 4 and None not in edges.get(k[:-5], [0.0]))
    out["ends"]["max_m"] = max(abs(v) for v in (ends["down"], ends["up"]) if v is not None)
    out["ends"]["graded"] = bool(None not in ends.values() and out["ends"]["max_m"] <= ENDS_LIMIT_M / 4)
    return out


def _inside_other(tr, name, p, tol=1e-6):
    for n, c, h in tr.boxes:
        if n == name:
            continue
        if all(abs(p[i] - c[i]) <= h[i] + tol for i in range(3)):
            return True
    return False


def face_audit(tr, scene, n_rays=80, seed=1) -> dict:
    """Every exposed face of every structure part in the robot's reach: the collision face against the drawn
    surface along the face's normal (+: the collision face lies outside the drawn surface)."""
    met = MetModel(tr)
    rg = np.random.default_rng(seed)
    out = {}
    for name, c, h, _inside in G.reach_parts(tr):
        if name.startswith("keep_out:"):
            continue
        c, h = np.asarray(c, float), np.asarray(h, float)
        box = G._in_reach(c, h)
        lo, hi = np.asarray(box[0]), np.asarray(box[1])
        for ax in range(3):
            for sg in (-1.0, 1.0):
                face = c[ax] + sg * h[ax]
                if face < G.REACH["xyz"[ax]][0] or face > G.REACH["xyz"[ax]][1]:
                    continue
                rows = []
                for _ in range(n_rays):
                    p = lo + (hi - lo) * rg.uniform(0.02, 0.98, 3)
                    p[ax] = face
                    if _inside_other(tr, name, p):
                        continue
                    o = p.copy()
                    o[ax] = face + sg * 0.06
                    v = np.zeros(3)
                    v[ax] = -sg
                    dm, nm = met.ray(o, v)
                    if nm != name or dm is None or abs(dm - 0.06) > 1e-6:
                        continue
                    dd, lab = scene.ray(o, v)
                    rows.append((p.tolist(), None if dd is None else float(dd - dm), lab))
                if not rows:
                    continue
                devs = [r[1] for r in rows if r[1] is not None]
                key = "%s %s%s" % (name, "-+"[sg > 0], "xyz"[ax])
                e = {"part": name, "axis": ax, "sign": sg, "face": float(face), "rays": len(rows),
                     "nothing_drawn": len(rows) - len(devs)}
                if devs:
                    a = np.asarray(devs)
                    e.update(median_m=float(np.median(a)), p10_m=float(np.percentile(a, 10)),
                             p90_m=float(np.percentile(a, 90)), max_m=float(a.max()), min_m=float(a.min()),
                             share_out=float(np.mean(a > G.SWEEP_MARGIN)), share_in=float(np.mean(a < -G.SWEEP_MARGIN)))
                    out_pts = [r[0] for r in rows if r[1] is not None and r[1] > G.SWEEP_MARGIN] + \
                        [r[0] for r in rows if r[1] is None]
                    if out_pts:
                        q = np.asarray(out_pts)
                        e["met_not_drawn_extent"] = {"lo": q.min(axis=0).tolist(), "hi": q.max(axis=0).tolist()}
                        e["met_not_drawn_points"] = [[round(float(v), 5) for v in pt] for pt in out_pts[:60]]
                e["drawn"] = sorted({r[2] for r in rows if r[2]})[:5]
                out[key] = e
    return out


def audit(tr, render_dir, seeds) -> dict:
    td = G.truth_description(tr)
    scene = DrawnScene(render_dir, tr)
    try:
        items = item_audit(tr, scene, td, seeds)
        belt = belt_audit(tr, scene, td, seeds)
        faces = face_audit(tr, scene)
    finally:
        scene.close()
    return {"format": "mstwin-drawn-audit/1", "seeds": len(seeds), "items": items, "belt": belt, "faces": faces,
            "rule": "an item is graded when its drawn and collision surfaces differ by at most a quarter of its "
                    "acceptance limit at every audited ray; a face of a part in reach whose collision surface lies "
                    "outside the drawn one by more than the sweeps' margin (%.3f m) is a keep-out to publish"
                    % G.SWEEP_MARGIN}


def main(argv=None):
    """python -m mstwin.drawn --hidden <dir> --render-dir <bundle> --out <json> [--seeds N]"""
    import argparse
    import hashlib
    from .truth import load_truth
    ap = argparse.ArgumentParser(prog="mstwin.drawn")
    ap.add_argument("--hidden", required=True)
    ap.add_argument("--render-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", type=int, default=30)
    a = ap.parse_args(argv)
    tr = load_truth(a.hidden)
    seeds = [hashlib.sha256(b"drawn audit %d" % k).digest() for k in range(a.seeds)]
    res = audit(tr, a.render_dir, seeds)
    with open(a.out, "w") as fh:
        json.dump(G._plain(res), fh, indent=1, sort_keys=True)
    bad = {k: (round(v["max_m"], 4), v["quarter_m"]) for k, v in res["items"].items() if not v["graded"]}
    print(json.dumps({"items_not_graded": bad, "belt": {k: v.get("graded") for k, v in res["belt"].items()}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
