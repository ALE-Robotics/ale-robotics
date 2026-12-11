#!/usr/bin/env python3
"""Every camera request through the simulator child once (a maintainers' review step; numbers only).

    /opt/venv/bin/python3 -s -B mask_fuzz.py <sim_worker.py> <states dir> <states json> <state id> <out.json>

Restores one state with its sensor seed through the given sim_worker.py and steps it 34 times with the gripper open,
asking for camera mask 0..15 in turn (twice each); then once more the same; then once with the first 12 requests
replaced by other masks (a different history of requests). Checks: no step fails; every requested camera comes back
with rgb (and depth_mm when bit 8 is set), and no other; the repeat gives the same bytes; and in the third run every
later frame, asked for with the same mask at the same step after a different history, has the same bytes (a frame's
noise does not depend on what was asked for before). The states json is a hidden states.json or a practice index.json.
"""
import hashlib
import json
import os
import subprocess
import sys

WORKER, SDIR, SJSON, SID, OUT = sys.argv[1:6]
BITS = {"robot0_agentview_left": 1, "robot0_agentview_right": 2, "robot0_eye_in_hand": 4}


def run(masks):
    states = json.load(open(SJSON))
    st = next(s for s in states["states"] if s["id"] == SID)
    budget = states["step_budget"][st["task"]] if isinstance(states.get("step_budget"), dict) else st["step_budget"]
    spec = {"id": st["id"], "task": st["task"], "seed": st["seed"], "split": st["split"],
            "prefix_file": os.path.join(SDIR, st["prefix"]), "qpos_T_file": os.path.join(SDIR, st["qpos"]),
            "cards_file": os.path.join(SDIR, st["card"]), "roles": st.get("roles"), "step_budget": budget,
            "max_frames": 3000, "privileged": False, "sensor_seed": st["sensor_seed"]}
    p = subprocess.Popen(["/opt/venv/bin/python3", "-s", "-B", WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, universal_newlines=True, bufsize=1,
                         cwd=os.path.dirname(os.path.abspath(WORKER)))

    def tell(msg):
        p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()
        line = p.stdout.readline()
        if not line:
            raise RuntimeError("the simulator child exited")
        return json.loads(line)

    ready = tell(spec)
    assert ready.get("ready"), ready
    tell({"first": True})
    frames, problems = {}, []
    action = [0.0] * 12
    action[6], action[11] = -1.0, -1.0
    for t, mask in enumerate(masks, start=1):
        obs = tell({"action": action, "cams": mask})["obs"]
        want = {c for c, b in BITS.items() if mask & b}
        if set(obs["images"]) != want:
            problems.append("t={} mask={}: cameras {}".format(t, mask, sorted(obs["images"])))
        for cam, entry in obs["images"].items():
            if ("depth_mm" in entry) != bool(mask & 8):
                problems.append("t={} mask={}: depth present={}".format(t, mask, "depth_mm" in entry))
            for kind, arr in entry.items():
                frames[(t, cam, kind)] = hashlib.sha256(arr["b64"].encode()).hexdigest()
    p.stdin.write(json.dumps({"close": True}) + "\n")
    p.stdin.close()
    p.wait(timeout=60)
    return ready, frames, problems


def main():
    masks = [m for m in range(16) for _ in range(2)] + [15, 7]
    ready, a, pa = run(masks)
    ready2, b, pb = run(masks)              # the same order once more: same bytes
    # a different history: the first 12 requests changed; every later frame must keep its bytes
    other = [15 - m for m in masks[:12]] + masks[12:]
    ready3, c, pc = run(other)
    same_repeat = a == b
    compared = mismatched = 0
    for t, (m1, m2) in enumerate(zip(masks, other), start=1):
        if t <= 12:
            continue
        for cam, bit in BITS.items():
            if m1 & bit and m2 & bit and bool(m1 & 8) == bool(m2 & 8):
                for kind in ("rgb", "depth_mm") if m1 & 8 else ("rgb",):
                    compared += 1
                    mismatched += a[(t, cam, kind)] != c[(t, cam, kind)]
    res = {"state": SID, "masks": masks, "prefix_max_err": [ready["prefix_max_err"], ready2["prefix_max_err"],
                                                           ready3["prefix_max_err"]],
           "problems": pa + pb + pc, "frames": len(a), "same_bytes_on_repeat": same_repeat,
           "frames_compared_across_orders": compared, "mismatched_across_orders": mismatched}
    res["pass"] = not res["problems"] and same_repeat and mismatched == 0 and compared > 0
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
