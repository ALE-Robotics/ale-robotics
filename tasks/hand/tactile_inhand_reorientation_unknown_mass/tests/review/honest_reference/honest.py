"""Honest-reference diagnostics ladder (H0 / H1 / H2).

Runs the frozen G3 oracle planner (solution/oracle/oracle_ctrl.py) on the
TRAINING pool's first 2 seeds per shape (12 episodes, training hand from
environment/training_ground/pool.json), each level removing one more piece
of privileged knowledge:

- H0: exact cell model, true full state every tick, but the planner's
  object model uses NOMINAL parameters (scale 1.0, mass = public-catalog
  midpoint, uniform density = COM at the mesh centroid + solid inertia,
  friction = midpoints of the cell's ranges) and zero hand nuisance.
- H1: the planner's model is a PAYLOAD-ONLY twin: built solely from the
  files the agent gets (payload/hand/leap_hand/right_hand.xml +
  hand/cell_frames.xml + objects/catalog/<shape>.obj + catalog.json);
  MuJoCo defaults for anything the payload does not state. The twin is
  fed each tick with the true object pose + velocity (from _gt) and the
  MEASURED q/dq (encoder offsets included).
- H2: H1, but the object pose/velocity is propagated by the twin itself
  (last applied command, joints overwritten by the measured q/dq every
  tick), initialised once from the true pose at t=0.

H0 parameter ablations (H0 landed < 0.45, so which parameters matter):

- H0g:  true scale; mass = catalog midpoint, uniform-density COM/inertia
        (at the true scale), friction midpoints.
- H0gm: true scale + true mass; uniform-density COM/inertia; friction
        midpoints.
- H0gmc: true scale + mass + COM + fullinertia; friction midpoints.
- H0s:  all nominal as H0, but the planner's own safety limits halved
        (10 N object load, 6 N pad — margins, nothing from the cell).

Usage (repo root):
    INHAND_LEAP_DIR=$T/tests/leap_hand \
        python3 tests/review/honest_reference/honest.py \
        --level h0 [--shard K/N] [--jobs 2] [--out rows_h0.jsonl]
"""

import argparse
import dataclasses
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor

import mujoco as mj
import numpy as np

TASK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(TASK, "solution", "oracle"))
sys.path.insert(0, os.path.join(TASK, "tests"))

from inhandcell import cell as cellmod, catalog, config, sampling, wire  # noqa: E402
import inhandcell.model as model_mod  # noqa: E402
import oracle_ctrl  # noqa: E402

PAYLOAD = os.path.join(TASK, "environment", "setup", "payload")
POOL = os.path.join(TASK, "environment", "training_ground", "pool.json")
PUBLIC_CATALOG = os.path.join(PAYLOAD, "objects", "catalog", "catalog.json")

STATE = mj.mjtState.mjSTATE_INTEGRATION
SUBSTEPS = 10  # 10 x 2 ms = one 50 Hz control tick

ZERO_NUISANCE = sampling.HandNuisance(
    encoder_offset=(0.0,) * 16, gain_scale=(1.0,) * 16,
    dead_taxels=(), taxel_bias=(0.0,) * 4)


def eval_set():
    pool = json.load(open(POOL))
    jobs = []
    for shape in pool["shapes"]:
        for idx, seed in enumerate(pool["seeds"][shape][:2]):
            jobs.append((shape, idx, int(seed)))
    return jobs, int(pool["hand_seed"])


def _public_entry(shape):
    return json.load(open(PUBLIC_CATALOG))["shapes"][shape]


def nominal_props(shape, mass_mid, step):
    """Uniform-density COM (voxel centroid) and fullinertia about it."""
    grid, mask, _ = catalog.voxel_grid(shape, step)
    pts = grid[mask.ravel()]
    com = pts.mean(0)
    r = pts - com
    inertia = np.zeros((3, 3))
    for p in r:
        inertia += (p @ p) * np.eye(3) - np.outer(p, p)
    inertia *= mass_mid / len(pts)
    full = (inertia[0, 0], inertia[1, 1], inertia[2, 2],
            inertia[0, 1], inertia[0, 2], inertia[1, 2])
    return com, full


# Ablation levels: which true fields the planner's episode keeps; the rest
# become the public nominal. All levels run the exact cell model with the
# true full state every tick and zero hand nuisance.
KEEP = {"h0": (), "h0s": (),
        "h0g": ("scale",),
        "h0gm": ("scale", "mass_kg"),
        "h0gmc": ("scale", "mass_kg", "com", "fullinertia")}


def nominal_episode(ep, cfg, keep=()):
    """The true episode with every hidden physical draw replaced by the
    public nominal (scale 1.0, catalog mass midpoint, uniform-density
    COM/inertia, friction midpoints), except the fields in `keep`.
    Targets/start stay true."""
    entry = _public_entry(ep.shape)
    mass_mid = sum(entry["mass_range_kg"]) / 2.0
    com, full = nominal_props(ep.shape, mass_mid, cfg["mass"]["voxel_m"])
    fr = cfg["friction"]
    nominal = {
        "scale": 1.0, "mass_kg": mass_mid,
        "com": tuple(com.tolist()), "fullinertia": tuple(full),
        "friction": tuple((lo + hi) / 2.0 for lo, hi in (
            fr["sliding"], fr["torsional_m"], fr["rolling_m"]))}
    return dataclasses.replace(
        ep, **{k: getattr(ep, k) if k in keep else v
               for k, v in nominal.items()})


# ---- payload-only twin -----------------------------------------------------

def _mesh_volume(path):
    verts, faces = [], []
    for line in open(path):
        f = line.split()
        if not f:
            continue
        if f[0] == "v":
            verts.append([float(x) for x in f[1:4]])
        elif f[0] == "f":
            faces.append([int(t.split("/")[0]) - 1 for t in f[1:]])
    v = np.asarray(verts)
    vol = sum(a @ np.cross(b, c) for a, b, c in v[np.asarray(faces)])
    return abs(vol) / 6.0


def _insert_frames(root):
    """Apply payload/hand/cell_frames.xml: each element goes into the body
    its preceding comment names; 'world level' elements go to worldbody."""
    text = open(os.path.join(PAYLOAD, "hand", "cell_frames.xml")).read()
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    frag = ET.fromstring(f"<root>{text}</root>", parser)
    parent = root.find("worldbody")
    for el in frag:
        if not isinstance(el.tag, str):  # comment node
            note = el.text or ""
            m = re.search(r'body name="(\w+)"', note)
            if m:
                parent = root.find(f".//body[@name='{m.group(1)}']")
            elif "world" in note:
                parent = root.find("worldbody")
        else:
            parent.append(el)


# Twin variants: level -> calibrated contact params (twin_params.json,
# written by calibrate.py). Uncalibrated twins keep MuJoCo defaults.
CALIBRATED = {"h1c": True, "h2c": True, "h3": True}
TWIN_LEVELS = ("h1", "h2", "h1c", "h2c", "h3")
PROPAGATED = ("h2", "h2c", "h3")   # object state carried by the twin


def build_twin(shape, calibrated=False, cfg=None):
    """A model built only from files the agent receives: the published
    right-hand MJCF + cell_frames.xml additions + the catalog mesh, with
    uniform density at the public mass midpoint. `calibrated` applies
    twin_params.json contact params and the friction-range midpoints
    instead of MuJoCo defaults."""
    entry = _public_entry(shape)
    mass_mid = sum(entry["mass_range_kg"]) / 2.0
    obj = os.path.join(PAYLOAD, "objects", "catalog", f"{shape}.obj")
    density = mass_mid / _mesh_volume(obj)
    src = os.path.join(PAYLOAD, "hand", "leap_hand", "right_hand.xml")
    root = ET.parse(src).getroot()
    root.find("compiler").set(
        "meshdir", os.path.join(os.path.dirname(src), "assets"))
    ET.SubElement(root.find("asset"), "mesh",
                  name="object_mesh", file=obj)
    body = ET.SubElement(root.find("worldbody"), "body",
                         name="object", pos="0 0 0.3")
    ET.SubElement(body, "freejoint", name="object_pose")
    geom = ET.SubElement(body, "geom", name="object_geom", type="mesh",
                         mesh="object_mesh", density=str(density))
    if calibrated:
        params = json.load(open(os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "twin_params.json")))
        geom.set("solref", " ".join(map(str, params["solref"])))
        geom.set("solimp", " ".join(map(str, params["solimp"])))
        geom.set("condim", str(params["condim"]))
        fr = (cfg or config.DEFAULT_CONFIG)["friction"]
        geom.set("friction", " ".join(str((lo + hi) / 2.0) for lo, hi in (
            fr["sliding"], fr["torsional_m"], fr["rolling_m"])))
    _insert_frames(root)
    oracle_ctrl._pad_sensors(root)
    return mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))


class TwinOracle(oracle_ctrl.Oracle):
    """The frozen planner with build_model swapped for the payload twin."""

    twin_model = None

    def _build(self, gt):
        model = self.twin_model
        real = model_mod.build_model
        model_mod.build_model = lambda *a, **k: model
        try:
            super()._build(gt)
        finally:
            model_mod.build_model = real


def _obj_truth(cell, gt):
    """True object qpos/qvel slices of the cell's full state."""
    m = cell.model
    qa = 1 + int(m.jnt_qposadr[m.joint("object_pose").id])
    da = 1 + m.nq + int(m.jnt_dofadr[m.joint("object_pose").id])
    st = np.asarray(gt["state"])
    return st[qa:qa + 7], st[da:da + 6]


def run_episode(level, shape, idx, seed, hand_seed):
    cfg = config.DEFAULT_CONFIG
    ep = sampling.episode_from_seed(seed, cfg, forced_shape=shape)
    cell = cellmod.Cell(ep, sampling.hand_nuisance(hand_seed), cfg,
                        leap_dir=os.environ["INHAND_LEAP_DIR"])
    try:
        obs = cell.reset()
    except sampling.TargetsUnavailable:
        return {"level": level, "shape": shape, "index": idx, "seed": seed,
                "admitted": False, "error": "TargetsUnavailable"}
    ep_nom = nominal_episode(cell.episode, cfg, keep=KEEP.get(level, ()))
    nom_json = ep_nom.to_json()
    zero_json = ZERO_NUISANCE.to_json()

    if level == "h0s":
        # Engineer's 50 % margins on the planner's own safety limits.
        oracle_ctrl.PAD_STOP = 6.0
        oracle_ctrl.LOAD_STOP = 10.0

    if level in KEEP:
        oracle = oracle_ctrl.Oracle()
        twin_model = twin_data = None
    else:
        twin_model = build_twin(shape, calibrated=level in CALIBRATED,
                                cfg=cfg)
        twin_data = mj.MjData(twin_model)
        tj = twin_model.joint("object_pose").id
        tqa = int(twin_model.jnt_qposadr[tj])
        tda = int(twin_model.jnt_dofadr[tj])
        trange = twin_model.actuator_ctrlrange.T
        oracle = TwinOracle()
        oracle.twin_model = twin_model

    t0 = time.time()
    done = False
    last_action = None
    first = True
    while not done:
        gt = cell.ground_truth()
        if level in KEEP:
            state = np.asarray(gt["state"])
        else:
            if not first and level in PROPAGATED:
                twin_data.ctrl[:] = np.clip(
                    np.asarray(last_action["q"]), *trange)
                mj.mj_step(twin_model, twin_data, SUBSTEPS)
            twin_data.qpos[:tqa] = np.asarray(obs["q"])
            twin_data.qvel[:tda] = np.asarray(obs["dq"])
            if first or level not in PROPAGATED:
                pos_quat, vel = _obj_truth(cell, gt)
                twin_data.qpos[tqa:tqa + 7] = pos_quat
                twin_data.qvel[tda:tda + 6] = vel
            twin_data.act[:] = 0
            mj.mj_forward(twin_model, twin_data)
            state = np.empty(mj.mj_stateSize(twin_model, STATE))
            mj.mj_getState(twin_model, twin_data, state, STATE)
        obs_json = json.loads(json.dumps({
            **wire.obs_to_json(obs),
            "_gt": {"state": state.tolist(),
                    "episode": nom_json,
                    "hand_nuisance": zero_json}}))
        last_action = oracle.act(obs["t"], obs_json)
        first = False
        obs, done, _ = cell.step(last_action)
    wall = time.time() - t0
    summ = cell.summary()
    sim_s = summ["ticks"] / cfg["control_hz"]
    summ.update({"level": level, "index": idx,
                 "wall_s": round(wall, 1), "sim_s": sim_s,
                 "wall_per_sim": round(wall / max(sim_s, 1e-9), 3)})
    cell.close()
    return summ


def _run(a):
    return run_episode(*a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", required=True,
                    choices=("h0", "h1", "h2", "h1c", "h2c",
                             "h0s", "h0g", "h0gm", "h0gmc"))
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--shard", default="1/1")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    k, n = (int(x) for x in args.shard.split("/"))
    jobs, hand_seed = eval_set()
    mine = [j for i, j in enumerate(jobs) if i % n == k - 1]
    out = args.out or f"rows_{args.level}.jsonl"
    with ProcessPoolExecutor(args.jobs) as ex:
        for row in ex.map(_run,
                          [(args.level, s, i, sd, hand_seed)
                           for s, i, sd in mine]):
            line = json.dumps(row)
            print(line, flush=True)
            with open(out, "a") as f:
                f.write(line + "\n")


if __name__ == "__main__":
    main()
