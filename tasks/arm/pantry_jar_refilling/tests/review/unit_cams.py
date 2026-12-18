"""Where each unit's cameras stand and how far its calibration on file is off (a maintainer's tool; the grader never
runs it).

Since version 2 a unit carries, beside its three jars' properties, per camera a mounting offset (the pose on file
against the equipment sheets' nominal pose) and a calibration error (the pose on file against the camera's true pose);
jar_sim.build mounts the cameras, jar_env reports the pose on file. The rule, fixed and committed before any value was
drawn (after lab_sample_handling's tests/review/unit_fit.py, rules 2, 4, 4b and 7):

1. Bounds. jar_sim.CALIB (the error) and jar_sim.OFFSET (the offset), read from its source: per camera kind ("wrist"
   for wrist_l and wrist_r, "fixed" for overhead, front and tray) a bound in mm for each translation component and in
   deg for each rotation component. The instruction and the equipment sheets state them.
2. Keys. `draw` takes two keys, os.urandom(16) (hex) each, and writes them with the bounds and the time to the record
   (tests/hidden/unit_cams.json) before any value is computed from them. It refuses to run while the record holds a
   draw that is not void.
3. Values. For unit u in u0..u5 (the scored units, tests/units.json) and d0, d1, d2 (the commissioning benches,
   environment/commission_service/bench.json), camera cam in jar_sim.CALIB_CAMS and component j in 0..5 (a rotation
   vector in deg, then a translation in mm, in the camera's own OpenCV frame):
       error  = round((2 * sha256("<key1>|calib|<u>|<cam>|<j>") / 2**256 - 1) * bound_j, 3)
       offset = round((2 * sha256("<key2>|offset|<u>|<cam>|<j>") / 2**256 - 1) * bound_j, 3)
   with the bounds of jar_sim.CALIB and jar_sim.OFFSET respectively. A value is never drawn again on its own.
4. View check, before anything is written: projected through each camera's true pose (nominal @ offset @
   inv(error), the way jar_sim.place_camera mounts it; no render), in every unit the tray's whole rim (its outer
   corners at the counter and at the rim's top) lies inside the `tray` and the `overhead` images, and the jar row's
   envelope (each of the three places with its jitter and the largest lid's radius, from the counter to the top of
   the tallest lid: jar_h 0.14 + 2.5 turns of thread + the lid) inside the `overhead` and the `front` images, each
   point at least MARGIN_PX pixels inside the image's edge. If one unit fails, the whole draw is void (recorded with
   the failures) and `draw` is run again: two new keys.
5. Write. `write` adds "calib" and "offset" to each unit of tests/units.json and of
   environment/commission_service/bench.json; it asserts that every unit's jars are unchanged and refuses unless the
   latest draw passed its view check.
6. Bounds amended (2026-11-25). A bound of jar_sim.CALIB or OFFSET that is set to zero after the draw (a camera class
   whose error could not be shown recoverable on site to the line of tests/review/observability.py) is
   recorded in the draw (`bounds_amended`: the time, the bounds before, the reason) and `write` is run again with
   the same keys: that class's values become zero, every other value stays as drawn.

    python3 -B tests/review/unit_cams.py draw  --record tests/hidden/unit_cams.json
    python3 -B tests/review/unit_cams.py write --record tests/hidden/unit_cams.json

Standard library and NumPy only (no simulator): it runs outside the task image.
"""

import argparse
import ast
import datetime
import hashlib
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
UNITS = os.path.join(TESTS, "units.json")
BENCH = os.path.join(TASK, "environment", "commission_service", "bench.json")
sys.dont_write_bytecode = True

FORMAT = "pantry_jar_refilling unit cameras 1"
SCORED = ("u0", "u1", "u2", "u3", "u4", "u5")
BENCHES = ("d0", "d1", "d2")
MARGIN_PX = 10.0
TALLEST = 0.14 + 2.5 * 0.005 + 0.020          # m above the counter: jar_h's top + the longest neck + a lid
LARGEST_LID = 0.035


def load(path):
    with open(path) as f:
        return json.load(f)


def dump(path, obj):
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f, indent=1)
        f.write("\n")
    os.replace(path + ".tmp", path)


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def frac(msg):
    return int.from_bytes(hashlib.sha256(msg.encode()).digest(), "big") / 2.0 ** 256


def constants():
    """jar_sim's numbers, read from its source (no simulator imported)."""
    src = open(os.path.join(TESTS, "jar_sim.py")).read()
    want = ("CALIB", "OFFSET", "CALIB_CAMS", "CAMERAS", "WRIST", "TABLE_Z", "TRAY_XY", "TRAY_HALF", "TRAY_RIM",
            "JAR_X", "JAR_YS", "JAR_JITTER")
    out = {}
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in want:
                try:
                    out[name] = ast.literal_eval(node.value)
                except ValueError:
                    pass
    z = out["TABLE_Z"]
    # CAMERAS and TRAY_XY are written with expressions of TABLE_Z and TRAY_XY: evaluated here with those names only
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id in ("TRAY_XY", "CAMERAS") and node.targets[0].id not in out:
            expr = ast.unparse(node.value).replace("np.array", "list")
            out[node.targets[0].id] = eval(expr, {"__builtins__": {}, "list": list, "TABLE_Z": z,  # noqa: S307
                                                  "TRAY_XY": out.get("TRAY_XY")})
    missing = [k for k in want if k not in out]
    if missing:
        raise SystemExit("jar_sim.py: cannot read " + ", ".join(missing))
    return out


def values(key, what, unit, c):
    """Rule 3: the six numbers of every camera of `unit` for `what` ("calib" or "offset")."""
    bound = c["CALIB"] if what == "calib" else c["OFFSET"]
    out = {}
    for cam in c["CALIB_CAMS"]:
        mm, deg = bound["wrist" if cam.startswith("wrist") else "fixed"]
        b = [deg] * 3 + [mm] * 3
        out[cam] = [round((2 * frac("%s|%s|%s|%s|%d" % (key, what, unit, cam, j)) - 1) * b[j], 3) + 0.0 for j in range(6)]
    return out


# ------------------------------------------------------------------------------------------- the view check
def _np():
    import numpy as np
    return np


def matrix(err):
    """jar_sim.calib_matrix: [rx, ry, rz (deg), tx, ty, tz (mm)] as a 4 x 4 transform."""
    np = _np()
    T = np.eye(4)
    e = np.asarray(err, float)
    v = np.radians(e[:3])
    th = float(np.linalg.norm(v))
    if th > 1e-12:
        k = v / th
        K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        T[:3, :3] = np.eye(3) + math.sin(th) * K + (1 - math.cos(th)) * K @ K
    T[:3, 3] = e[3:] * 1e-3
    return T


def nominal_cv(pos, tgt):
    """A fixed camera's nominal pose in the OpenCV convention (jar_sim.look_at, turned by diag(1, -1, -1))."""
    np = _np()
    f = np.asarray(tgt, float) - np.asarray(pos, float)
    f /= np.linalg.norm(f)
    r = np.cross(f, [0, 0, 1.0])
    r /= np.linalg.norm(r)
    R = np.column_stack([r, np.cross(r, f), -f]) @ np.diag([1.0, -1.0, -1.0])
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = R, pos
    return T


def envelope_points(c):
    """The tray's rim and the jar row's envelope as world points (rule 4)."""
    z0 = c["TABLE_Z"]
    tx, ty = c["TRAY_XY"]
    hx, hy = c["TRAY_HALF"][0] + 0.008, c["TRAY_HALF"][1] + 0.008       # the rim's outer edge (jar_sim.build)
    tray = [(tx + sx * hx, ty + sy * hy, z0 + dz) for sx in (-1, 1) for sy in (-1, 1) for dz in (0.0, c["TRAY_RIM"])]
    row = []
    jx, jy = c["JAR_JITTER"]
    for y in c["JAR_YS"]:
        for k in range(16):
            a = 2 * math.pi * k / 16
            for sx in (-1, 1):
                for sy in (-1, 1):
                    for dz in (0.0, TALLEST):
                        row.append((c["JAR_X"] + sx * jx + LARGEST_LID * math.cos(a),
                                    y + sy * jy + LARGEST_LID * math.sin(a), z0 + dz))
    return {"tray": tray, "row": row}


def view_check(unit_vals, c):
    """Rule 4 for one unit: the worst margin (px) of each (camera, envelope) pair and the failures."""
    np = _np()
    pts = envelope_points(c)
    need = {"tray": ("tray", "overhead"), "row": ("overhead", "front")}
    out, fails = {}, []
    for env, cams in need.items():
        P = np.array(pts[env], float)
        for cam in cams:
            pos, tgt, fovy, w, h = c["CAMERAS"][cam]
            T = nominal_cv(np.array(pos, float), np.array(tgt, float)) @ matrix(unit_vals["offset"][cam]) \
                @ np.linalg.inv(matrix(unit_vals["calib"][cam]))
            pc = (P - T[:3, 3]) @ T[:3, :3]                                # world -> camera (rows)
            f = (h / 2) / math.tan(math.radians(fovy) / 2)
            if np.any(pc[:, 2] <= 0.05):
                margin = -1e9
            else:
                u = f * pc[:, 0] / pc[:, 2] + w / 2
                v = f * pc[:, 1] / pc[:, 2] + h / 2
                margin = float(min(u.min(), (w - u).min(), v.min(), (h - v).min()))
            out["%s_in_%s" % (env, cam)] = round(margin, 1)
            if margin < MARGIN_PX:
                fails.append("%s in %s: %.1f px" % (env, cam, margin))
    return out, fails


# ------------------------------------------------------------------------------------------- commands
def cmd_draw(a):
    rec = load(a.record) if os.path.exists(a.record) else {"format": FORMAT, "rule": "tests/review/unit_cams.py "
                                                           "(module docstring)", "draws": []}
    if any(d["status"] != "void" for d in rec["draws"]):
        raise SystemExit("%s holds a draw that is not void: one draw per record" % a.record)
    c = constants()
    d = {"draw": len(rec["draws"]) + 1, "drawn_utc": utc_now(), "key_calib": os.urandom(16).hex(),
         "key_offset": os.urandom(16).hex(), "source": "os.urandom(16) each",
         "calib_bounds_mm_deg": {k: list(v) for k, v in c["CALIB"].items()},
         "offset_bounds_mm_deg": {k: list(v) for k, v in c["OFFSET"].items()}, "status": "open"}
    rec["draws"].append(d)
    dump(a.record, rec)                       # the keys are on disk before any value is computed from them
    check, failed = {}, {}
    for u in SCORED + BENCHES:
        vals = {"calib": values(d["key_calib"], "calib", u, c), "offset": values(d["key_offset"], "offset", u, c)}
        check[u], f = view_check(vals, c)
        if f:
            failed[u] = f
    d["view_check"] = {"margin_px": MARGIN_PX, "worst_margin_px": check}
    if failed:
        d.update(status="void", void_reason="view check: " + "; ".join("%s: %s" % (u, ", ".join(f))
                                                                         for u, f in sorted(failed.items())))
    else:
        d["status"] = "passed"
    dump(a.record, rec)
    print("draw %d: %s" % (d["draw"], d["status"] if not failed else d["void_reason"]))


def cmd_write(a):
    rec = load(a.record)
    d = rec["draws"][-1]
    if d["status"] not in ("passed", "written"):
        raise SystemExit("the latest draw is %s: draw again" % d["status"])
    c = constants()
    for path, names in ((UNITS, SCORED), (BENCH, BENCHES)):
        doc = load(path)
        before = {u: json.dumps(doc["units"][u]["jars"], sort_keys=True) for u in names}
        if set(doc["units"]) != set(names):
            raise SystemExit("%s: the units are %s, not %s" % (path, sorted(doc["units"]), list(names)))
        for u in names:
            doc["units"][u]["calib"] = values(d["key_calib"], "calib", u, c)
            doc["units"][u]["offset"] = values(d["key_offset"], "offset", u, c)
            assert json.dumps(doc["units"][u]["jars"], sort_keys=True) == before[u], (path, u)
        dump(path, doc)
    d.update(status="written", written_utc=utc_now())
    dump(a.record, rec)
    print("written: tests/units.json (%s), environment/commission_service/bench.json (%s)" % (
        ", ".join(SCORED), ", ".join(BENCHES)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("draw", cmd_draw), ("write", cmd_write)):
        sp = sub.add_parser(name)
        sp.add_argument("--record", required=True)
        sp.set_defaults(fn=fn)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
