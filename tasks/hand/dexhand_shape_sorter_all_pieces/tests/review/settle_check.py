"""The units' settle check (tests/review/units_rule.txt, last paragraph): a measurement, not a selection.

For every graded scene: the nominal settle, World({pieces, box}).settle() with the nominal physics and no calibration
error (the state the agent's start images show), against the grader's settle of each unit,
World({pieces, box, physics: unit, calibration}).settle(). Per unit and piece: the centroid shift and the largest
displacement of a hull point (sorter/geometry.json), in metres. Maintainers' tool; nothing runs it at verify.

usage (in the task image, with the image's numerics settings):
  /opt/venv/bin/python3 -B settle_check.py <dir holding sorter/> <layouts.json> <out.json>
"""
import json
import sys
import time


def main():
    sorter_parent, layouts_path, out_path = sys.argv[1:4]
    sys.path.insert(0, sorter_parent)
    import numpy as np
    from sorter import config as C
    from sorter import quat as Q
    from sorter import world as W

    hull = {n: np.array(W.GEOMETRY["pieces"][n]["hull"], float) for n in C.PIECES}
    cen = {n: np.array(W.GEOMETRY["pieces"][n]["centroid"], float) for n in C.PIECES}

    def settled(layout):
        w = W.World(layout)
        w.settle()
        poses = {n: (np.array(p, float), np.array(q, float)) for n, (p, q) in w.piece_poses().items()}
        nonfinite = bool(w.nonfinite)
        w.close()
        return poses, nonfinite

    def points(pose, pts):
        p, q = pose
        return np.array([Q.apply(q, h) + p for h in pts])

    with open(layouts_path) as fh:
        layouts = json.load(fh)
    out = {"scenes": {}}
    worst = {"centroid_m": 0.0, "hull_m": 0.0}
    for inst in sorted(layouts):
        lay = layouts[inst]
        t0 = time.time()
        nom, nf0 = settled({"pieces": lay["pieces"], "box": lay.get("box", {})})
        units = []
        for k, unit in enumerate(lay["units"]):
            got, nf = settled({"pieces": lay["pieces"], "box": lay.get("box", {}), "physics": unit,
                               "calibration": lay["calibration"]})
            per = {}
            for n in C.PIECES:
                dc = float(np.linalg.norm(points(got[n], [cen[n]])[0] - points(nom[n], [cen[n]])[0]))
                dh = float(np.max(np.linalg.norm(points(got[n], hull[n]) - points(nom[n], hull[n]), axis=1)))
                per[n] = {"centroid_m": dc, "hull_m": dh}
                worst["centroid_m"] = max(worst["centroid_m"], dc)
                worst["hull_m"] = max(worst["hull_m"], dh)
            units.append({"unit": k, "nonfinite": nf, "pieces": per,
                          "max_centroid_m": max(v["centroid_m"] for v in per.values()),
                          "max_hull_m": max(v["hull_m"] for v in per.values())})
            print("[settle_check] %s unit %d: max centroid shift %.4f mm, max hull-point shift %.4f mm%s" % (
                inst, k, units[-1]["max_centroid_m"] * 1e3, units[-1]["max_hull_m"] * 1e3,
                " NONFINITE" if nf else ""), file=sys.stderr, flush=True)
        out["scenes"][inst] = {"nominal_nonfinite": nf0, "units": units, "wall_s": round(time.time() - t0, 1)}
    out["worst"] = worst
    out["stop_line_m"] = 5e-5
    out["stop"] = worst["hull_m"] > 5e-5 or any(u["nonfinite"] for s in out["scenes"].values() for u in s["units"])
    with open(out_path, "w") as fh:
        json.dump(out, fh, indent=1)
    print("[settle_check] worst over the 16 units: centroid %.4f mm, hull point %.4f mm; stop line 0.05 mm: %s" % (
        worst["centroid_m"] * 1e3, worst["hull_m"] * 1e3, "STOP" if out["stop"] else "below"), file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
