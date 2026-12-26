"""The site survey pack: what a surveyor brings back from the station, and the conveyor's product data sheet.

    plan = survey_plan(secret, truth)            # every shot: file name, camera pose, references in view
    write_pack(plan, truth, render_dir, out)     # renders the shots and writes the pack

The pack (``out``):
  photos/P01.jpg ...          hand-held photographs (standing height, a few low and high), 1600 x 1200, JPEG
  fixed/<camera>_board_<k>.png  frames of the two fixed station cameras: the target board on the standing belt
  clips/<clip>/<camera>_<ms>.png  time-stamped frames of the fixed cameras: the reference carton riding the belt
  survey.json                 what each file is, the references and the frame S (no camera pose, no measured value)
  station_datasheet.md        the conveyor's and the cameras' product data (from datasheet.json)

The plan (poses, placements, times) is separate from the renderer: ``survey_render.render_plan`` draws a plan with
MuJoCo's classic renderer; another renderer can draw the same plan to the same file names. Every pose is drawn from
the task secret (purpose ``survey/...``) and never written into the pack.
"""

from __future__ import annotations

import json
import math
import os

import numpy as np

from .survey_scene import REFERENCES
from .truth import _uniforms, draw

__all__ = ["survey_plan", "write_pack", "datasheet_markdown", "FOCAL_CLASSES", "ANCHORS", "PHOTO_SIZE",
           "load_datasheet", "DATASHEET_FILE", "plan_for_renderer", "carton_y", "carton_xy"]

HERE = os.path.dirname(os.path.abspath(__file__))
DATASHEET_FILE = os.path.join(HERE, "datasheet.json")
# the station's look (class gains of the render set): the station package's, beside this one
LOOK_FILE = os.path.join(os.path.dirname(HERE), "msstation", "look_config", "look.json")
PHOTO_SIZE = (1600, 1200)
RUN_DOWN_S = 0.05

# focal classes of the hand-held camera: the horizontal field of view of the class's nominal focal length (degrees); each
# photograph's true field lies within 3 % of its class's nominal focal length
FOCAL_CLASSES = {"wide": 73.7, "normal": 54.4, "tele": 39.6}

# the photographs' stations: (name, eye position, aim point, focal class, board on the belt); the eye and the aim
# are jittered per task
ANCHORS = [
    ("bay_centre", (-0.55, 0.05, 1.62), (0.40, 0.0, 0.90), "wide", True),
    ("bay_upstream", (-0.45, -0.75, 1.60), (0.40, -0.20, 0.90), "normal", True),
    ("bay_downstream", (-0.45, 0.75, 1.58), (0.40, 0.10, 0.90), "normal", True),
    ("bay_low", (-0.25, 0.62, 0.55), (0.40, 0.20, 0.50), "wide", False),
    ("bay_ladder", (-0.60, 0.00, 2.30), (0.30, 0.00, 0.70), "wide", True),
    ("far_centre", (1.55, 0.10, 1.65), (0.30, 0.00, 0.85), "wide", True),
    ("far_upstream", (1.35, -1.10, 1.60), (0.38, -0.85, 0.95), "normal", False),
    ("far_downstream", (1.35, 1.10, 1.60), (0.38, 0.85, 0.85), "normal", False),
    ("far_low", (1.10, 0.45, 0.55), (0.38, 0.00, 0.45), "wide", False),
    ("far_ladder", (1.65, -0.30, 2.40), (0.30, 0.00, 0.80), "wide", True),
    ("end_upstream", (0.45, -2.10, 1.62), (0.38, 0.40, 0.95), "normal", False),
    ("end_downstream", (0.55, 2.10, 1.62), (0.38, -0.40, 0.95), "normal", False),
    ("end_drive", (0.95, 1.85, 0.85), (0.45, 1.00, 0.70), "wide", False),
    ("bay_infeed_cam", (-0.40, -1.00, 1.50), (0.38, -0.72, 1.75), "normal", False),
    ("bay_head_cam", (-0.35, 0.68, 1.50), (0.12, 0.00, 1.42), "normal", False),
    ("bay_window_end", (-0.15, -0.55, 1.30), (0.15, -0.42, 0.93), "tele", False),
    ("far_scan_line", (1.20, 0.80, 1.45), (0.38, 0.95, 0.92), "tele", False),
    ("far_index_zone", (1.25, -0.25, 1.50), (0.38, -0.02, 0.90), "tele", True),
    ("bay_frame_low_up", (-0.32, -0.50, 0.80), (0.15, 0.05, 0.86), "normal", False),
    ("bay_frame_low_down", (-0.32, 0.50, 0.80), (0.15, -0.05, 0.86), "normal", False),
    ("far_infeed_cam", (1.30, -0.95, 1.55), (0.38, -0.72, 1.85), "wide", False),
]


# where the data sheet's text holds the conveyor's installation tolerance (filled from the station's configuration)
TOLERANCE_TOKEN = "<conveyor tolerance>"


def tolerance_words(tol: dict) -> str:
    """The conveyor's installation tolerance as the data sheet prints it."""
    return ("within %.3f across the belt (S x), %.3f along it (S y), %.3f in height and %.2f deg in heading, either "
            "way" % (tol["across_m"], tol["along_m"], tol["height_m"], tol["yaw_deg"]))


def load_datasheet(path=None, station_config=None) -> dict:
    """The data sheet's data with the conveyor's installation tolerance of the station's configuration
    (``station_config``: a file; default the station package's), read by ``truth.read_station_config`` and
    ``truth.conveyor_tolerance``, the readers the hidden table's build uses. The tolerance has that one source:
    without the file (OSError) or without its ``installation_tolerance.conveyor`` (``truth.MissingTolerance``) the
    data sheet is not made."""
    from .truth import conveyor_tolerance, read_station_config
    with open(path or DATASHEET_FILE) as fh:
        ds = json.load(fh)
    words = tolerance_words(conveyor_tolerance(read_station_config(station_config)))

    def fill(v):
        if isinstance(v, str):
            return v.replace(TOLERANCE_TOKEN, words)
        if isinstance(v, list):
            return [fill(x) for x in v]
        if isinstance(v, dict):
            return {k: fill(x) for k, x in v.items()}
        return v

    return fill(ds)


def _rng_u(secret, purpose, counters, n):
    return _uniforms(draw(secret, purpose, counters, 8 * n))


def _look_rot(pos, aim, roll_rad=0.0):
    f = np.asarray(aim, float) - np.asarray(pos, float)
    f /= np.linalg.norm(f)
    r = np.cross(f, [0.0, 0.0, 1.0])
    r /= np.linalg.norm(r)
    dn = np.cross(f, r)
    c, s = math.cos(roll_rad), math.sin(roll_rad)
    r2, d2 = c * r + s * dn, -s * r + c * dn
    return np.column_stack([r2, d2, f])


def _fovy_from_hfov(hfov_deg, w, h):
    return math.degrees(2.0 * math.atan(math.tan(math.radians(hfov_deg) / 2.0) * h / w))


def _stated(pose):
    """A placement as the pack states it: the centre to the millimetre, the heading to a tenth of a degree."""
    x, y, z, yaw = (float(v) for v in pose)
    return (round(x, 3), round(y, 3), z, math.radians(round(math.degrees(yaw), 1)))


def _stated_reach(tr, y) -> float:
    """How far the installed belt's centre line may stand across from its drawing at S y (the published tolerance:
    across, and the heading's lever about the conveyor's centre)."""
    t = tr.data["conveyor_tolerance"]
    return float(t["across_m"]) + abs(float(y)) * math.tan(math.radians(float(t["yaw_deg"])))


def survey_plan(secret: bytes, tr) -> dict:
    """Every shot of the pack with its (hidden) pose: {"photos": [...], "fixed": [...], "clips": {...},
    "board_photo": pose, "speed_m_s": v}.

    What the pack states does not depend on the station's installation: the board's placements are drawn in S
    about the DRAWING's centre line (inside the belt for every installation the tolerance admits: the surveyor
    sets the board out at stated S places), the carton's start inside the drawing's set-down zone shrunk by the
    tolerance along; the board lies flat on the belt's top and the carton rides the belt where they stand as
    installed (their heights and the carton's path across are not stated)."""
    st = tr.data["station"]
    # the references lie on the belt as installed (its top); their stated places come from the drawing
    h = tr.belt_top
    cx = float(st["belt_center_x"])
    hx = float(st["belt_width"]) / 2
    B = REFERENCES["board"]
    bdiag = 0.5 * math.hypot(*B["size_m"])
    # the board in the photographs: in the work window, on the belt
    u = _rng_u(secret, "survey/board-photo", ["survey"], 3)
    y_b = -0.25 + 0.5 * u[1]
    board_photo = _stated((cx + (u[0] - 0.5) * 2 * (hx - bdiag - 0.02 - _stated_reach(tr, y_b)), y_b, h,
                           (u[2] - 0.5) * 2 * math.pi))
    photos = []
    W, H = PHOTO_SIZE
    for k, (name, eye, aim, fclass, board) in enumerate(ANCHORS):
        u = _rng_u(secret, "survey/photo", ["survey", name], 8)
        eye = np.asarray(eye, float) + np.array([(u[0] - 0.5) * 0.24, (u[1] - 0.5) * 0.24, (u[2] - 0.5) * 0.08])
        aim = np.asarray(aim, float) + np.array([(u[3] - 0.5) * 0.2, (u[4] - 0.5) * 0.2, (u[5] - 0.5) * 0.1])
        roll = math.radians((u[6] - 0.5) * 6.0)
        hfov_nom = FOCAL_CLASSES[fclass]
        f_nom = 0.5 * W / math.tan(math.radians(hfov_nom) / 2.0)
        f = f_nom * (1.0 + (u[7] - 0.5) * 0.06)
        fovy = math.degrees(2.0 * math.atan(0.5 * H / f))
        photos.append({"file": "photos/P%02d.jpg" % (k + 1), "name": name, "pos": eye.tolist(),
                       "R_cv": _look_rot(eye, aim, roll).tolist(), "fovy_deg": fovy, "size": [W, H],
                       "focal_class": fclass, "board": board_photo if board else None})
    # the fixed cameras: the board on the standing belt at several places
    fixed = []
    places = [(-1.10, "infeed"), (-0.85, "infeed"), (-0.60, "infeed"), (-0.40, "both"), (-0.15, "head"),
              (0.10, "head"), (0.30, "head")]
    for k, (y0, cams) in enumerate(places):
        u = _rng_u(secret, "survey/board-fixed", ["survey", k], 3)
        y_b = y0 + (u[1] - 0.5) * 0.08
        pose = _stated((cx + (u[0] - 0.5) * 2 * (hx - bdiag - 0.02 - _stated_reach(tr, y_b)), y_b, h,
                        (u[2] - 0.5) * 2 * math.pi))
        for cam in (("infeed", "head") if cams == "both" else (cams,)):
            fixed.append({"file": "fixed/%s_board_%d.png" % (cam, k + 1), "camera": cam, "board": pose,
                          "placement": k + 1})
    # the clips: the reference carton set down on the centre line, riding the running belt, then on the indexing
    # belt (it stops in the indexing zone and stands there: nothing takes it on)
    u = _rng_u(secret, "survey/clip", ["survey"], 3)
    v = 0.15 + 0.10 * u[0]
    sd0, sd1 = (float(v) for v in tr.data["lines"]["set_down_y"])
    m = float(tr.data["conveyor_tolerance"]["along_m"])
    y0 = round(sd0 + m + (sd1 - sd0 - 2 * m) * u[1], 3)
    yaw = math.radians(round((u[2] - 0.5) * 10.0, 1))
    clips = {}
    for clip, T, dt in (("running", 9.0, 0.25), ("indexing", 9.0, 0.5)):
        frames = []
        t = 0.0
        while t <= T + 1e-9:
            frames.append(round(t, 3))
            t += dt
        clips[clip] = {"speed_m_s": v, "y0": y0, "yaw": yaw, "times": frames}
    return {"photos": photos, "fixed": fixed, "clips": clips, "board_photo": board_photo, "speed_m_s": v}


def carton_xy(tr, clip: dict, mode: str, t: float) -> tuple:
    """(x, y) in S of the reference carton's centre at time t: on the belt's centre line as installed, at
    ``carton_y``."""
    y = carton_y(tr, clip, mode, t)
    return tr.belt_x(y), y


def carton_y(tr, clip: dict, mode: str, t: float) -> float:
    """The reference carton's centre along the belt at time t (S y): it rides at the belt speed along the belt's
    travel as installed; on the indexing belt the drive halts once its centre is in the indexing zone and the belt
    stands within RUN_DOWN_S (a linear run-down: the carton stops at most 10 mm into the zone at the fastest
    belt)."""
    v, y0 = float(clip["speed_m_s"]) * float(tr.belt["travel"][1]), float(clip["y0"])
    y = y0 + v * t
    if mode == "indexing":
        z0 = float(tr.lines["indexing_zone_y"][0])
        if y > z0:
            t_in = (z0 - y0) / v
            tau = min(t - t_in, RUN_DOWN_S)
            y = z0 + v * (tau - tau * tau / (2 * RUN_DOWN_S))
    return y


def datasheet_markdown(ds: dict) -> str:
    """The data sheet as the agent reads it."""
    out = ["# " + ds["title"], "", ds["intro"], ""]
    for sec in ds["sections"]:
        out += ["## " + sec["title"], ""]
        for p in sec.get("text", []):
            out += [p, ""]
        if sec.get("table"):
            hdr = sec["table"][0]
            out.append("| " + " | ".join(hdr) + " |")
            out.append("|" + "---|" * len(hdr))
            for row in sec["table"][1:]:
                out.append("| " + " | ".join(str(c) for c in row) + " |")
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def survey_description(plan: dict, tr, ds: dict) -> dict:
    """``survey.json``: what each file is (no pose, no measured value)."""
    def board(pose):
        x, y, _z, yaw = (float(v) for v in pose)
        return {"centre_x_m": round(x, 3), "centre_y_m": round(y, 3),
                "long_side_heading_deg": round(math.degrees(math.atan2(math.sin(yaw), math.cos(yaw))), 1),
                "lying": "flat on the belt's top, printed face up"}

    photos = []
    for p in plan["photos"]:
        e = {"file": p["file"], "camera": "hand-held camera, %d x %d pixels" % tuple(p["size"]),
             "focal_class": p["focal_class"], "board_on_belt": p["board"] is not None, "staff_on_datum": True}
        if p["board"] is not None:
            e["board"] = board(p["board"])
        photos.append(e)
    fixed = [{"file": f["file"], "camera": f["camera"], "what": "the target board lying on the standing belt, "
              "placement %d" % f["placement"], "board": board(f["board"])} for f in plan["fixed"]]
    clips = []
    for name, c in plan["clips"].items():
        files = [{"file": "clips/%s/%s_%05d.png" % (name, cam, int(round(t * 1000))), "camera": cam, "t_s": t}
                 for t in c["times"] for cam in ("infeed", "head")]
        clips.append({"clip": name, "belt": ("the belt running at the survey's speed" if name == "running" else
                                             "the belt in indexing mode at the survey's speed"),
                      "what": "the reference carton set down in the set-down zone at t = 0, riding the belt",
                      "carton_at_t0": {"centre_y_m": round(float(c["y0"]), 3),
                                       "long_side_heading_deg": round(math.degrees(float(c["yaw"])), 1),
                                       "across": "on the belt's centre line"},
                      "frames": files})
    fcl = {k: {"horizontal_field_deg_nominal": v, "note": "each photograph's focal length lies within 3 % of its "
                                                           "class's nominal one; no distortion"}
            for k, v in FOCAL_CLASSES.items()}
    return {"format": "mstwin-survey/1",
            "frame": {"name": "S", "origin": "on the hall floor 10 mm below the centre of the datum mark on the "
                                             "robot's floor plate", "x": "along the floor plate's 0.72 m edges, "
                                                                          "toward the conveyor",
                      "y": "along the floor plate's 0.80 m edges, so that x, y, z are right-handed",
                      "z": "up (plumb)", "units": "metres"},
            "references": {k: v["note"] for k, v in REFERENCES.items()},
            "reference_sizes": {k: {kk: vv for kk, vv in v.items() if kk != "note"} for k, v in REFERENCES.items()},
            "focal_classes": fcl,
            "photos": photos, "fixed_camera_frames": fixed, "clips": clips,
            "fixed_cameras": {"note": "the frames are the station cameras' own images (colour, 8 bit, sensor noise "
                                      "of about 2 grey levels); their optics and drawing poses are in the data "
                                      "sheet; the installed cameras differ from the drawing within its tolerances"},
            "notes": ["The robot bay is empty in every picture: no robot and no riser stand on the floor plate.",
                      "Camera poses of the photographs are not recorded.",
                      "The board's placements are stated with each file (its centre in S to the millimetre, the "
                      "heading of its long side from the x axis toward y); in the photographs it lies at one "
                      "placement, stated with each photograph that shows it.",
                      "The carton's place at t = 0 is stated with each clip (its centre's y in S to the millimetre, "
                      "on the belt's centre line, the heading of its long side); after that it rides the belt.",
                      "Nothing else moved between the pictures."]}


def write_pack(plan: dict, tr, render_dir: str, out: str, look=None, ds=None, render=True) -> dict:
    """Render and write the pack into ``out``; returns {"files": n, "bytes": n}."""
    ds = ds or load_datasheet()
    os.makedirs(out, exist_ok=True)
    desc = survey_description(plan, tr, ds)
    with open(os.path.join(out, "survey.json"), "w") as fh:
        json.dump(desc, fh, indent=1)
    with open(os.path.join(out, "station_datasheet.md"), "w") as fh:
        fh.write(datasheet_markdown(ds))
    if render:
        from .survey_render import render_plan
        render_plan(plan, tr, render_dir, out, look=look)
    n = b = 0
    for root, _d, files in os.walk(out):
        for f in files:
            n += 1
            b += os.path.getsize(os.path.join(root, f))
    return {"files": n, "bytes": b}


def plan_for_renderer(plan: dict, tr) -> dict:
    """The plan in a renderer-neutral form (works side only: it holds every pose): per shot its file, the camera
    (position in S, OpenCV axes as columns, vertical field, size) and where the board and the carton are; the
    references' geometry (``REFERENCES``), the tape marks and the head camera's bracket boxes. A path tracer draws
    the same pack from it."""
    from .survey_scene import REFERENCES as REF, tape_marks
    shots = []
    for p in plan["photos"]:
        shots.append({"file": p["file"], "camera": {"pos": p["pos"], "R_cv": p["R_cv"], "fovy_deg": p["fovy_deg"],
                                                    "size": p["size"]}, "board": p["board"], "carton": None})
    for f in plan["fixed"]:
        c = tr.cameras[f["camera"]]["installed"]
        T = np.asarray(c["T_S_cam"], float)
        cam = {"pos": T[:3, 3].tolist(), "R_cv": T[:3, :3].tolist(), "fovy_deg": c["fovy_deg"],
               "size": [c["width"], c["height"]]}
        shots.append({"file": f["file"], "camera": cam, "board": f["board"], "carton": None})
    h = tr.belt_top
    for name, c in plan["clips"].items():
        for t in c["times"]:
            cx_t, cy_t = carton_xy(tr, c, name, t)
            for camname in ("infeed", "head"):
                ci = tr.cameras[camname]["installed"]
                T = np.asarray(ci["T_S_cam"], float)
                shots.append({"file": "clips/%s/%s_%05d.png" % (name, camname, int(round(t * 1000))),
                              "camera": {"pos": T[:3, 3].tolist(), "R_cv": T[:3, :3].tolist(),
                                         "fovy_deg": ci["fovy_deg"], "size": [ci["width"], ci["height"]]},
                              "board": None, "carton": [cx_t, cy_t, h, c["yaw"]], "t_s": t})
    return {"format": "mstwin-survey-plan/1", "frame": "S", "references": REF,
            "tape_marks": [{"kind": k, "y": y, "centre": list(map(float, ch[0])), "half": list(map(float, ch[1]))}
                           for k, y, ch in tape_marks(tr)],
            "head_camera_bracket": [{"name": n, "centre": list(c), "half": list(hh)} for n, c, hh in tr.boxes
                                    if n.startswith("head_camera")],
            "bay_empty": True, "shots": shots}


def main(argv=None):
    """python -m mstwin.survey --secret-file <hex file> --hidden <hidden dir> --render-dir <bundle> --out <pack>
    [--depth <folder>] [--look <look.json>]: the pack of the task secret in the file (64 hex digits) for the station
    of the hidden folder (``build_hidden``); the look defaults to the station package's (``LOOK_FILE``). The classic
    renderer on OSMesa needs an address space well above 12 GB (it reserves it; the resident peak is about 1.4 GB)."""
    import argparse
    ap = argparse.ArgumentParser(prog="mstwin.survey")
    ap.add_argument("--secret-file", required=True)
    ap.add_argument("--hidden", required=True)
    ap.add_argument("--render-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--depth", default=None)
    ap.add_argument("--look", default=LOOK_FILE)
    a = ap.parse_args(argv)
    from .truth import load_truth
    from .survey_render import render_plan
    with open(a.secret_file) as fh:
        secret = bytes.fromhex(fh.read().strip())
    look = None
    if a.look:
        with open(a.look) as fh:
            look = json.load(fh)
    tr = load_truth(a.hidden)
    plan = survey_plan(secret, tr)
    write_pack(plan, tr, a.render_dir, a.out, look=look, render=False)
    render_plan(plan, tr, a.render_dir, a.out, look=look, depth_dir=a.depth)
    n = sum(len(f) for _r, _d, f in os.walk(a.out))
    print(json.dumps({"files": n, "out": a.out}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
