"""Deterministic ND-8W storage and the common admission and verifier reader."""

import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
RULE = ROOT / "review/panel_rule.md"
CONFIG = dict(
    instruments=8,
    episodes_per_instrument=6,
    episode_seconds=20.0,
    skip_seconds=0.25,
    friction_spread=0.03,
    lag_spread=0.03,
    program_timeout_s=600,
)
KINDS = {"reach", "hold", "tremor", "grasp", "arc"}


def require(test, why):
    if not test:
        raise ValueError(why)


def encode(x):
    return json.dumps(
        x,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        default=lambda v: v.tolist(),
    ).encode()


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(x):
    return hashlib.sha256(encode(x)).hexdigest()


def geometry(spec):
    return fingerprint([spec["R"], spec["pos"]])


def check_config(cfg):
    require(all(cfg.get(k) == v for k, v in CONFIG.items()), "configuration drift")


def pack(path, folder, case):
    world = dict(
        instrument=case["inst"].as_dict(),
        end=case["rec"]["end"],
        spec=case["rec"]["spec"],
        offset=case["rec"]["offset"],
        runs=[
            {k: e[k] for k in ("id", "scale_r", "scale_tau")} for e in case["episodes"]
        ],
    )
    members = {
        f.relative_to(folder).as_posix(): f for f in folder.rglob("*") if f.is_file()
    }
    require("world.json" not in members, "private metadata collision")
    with ZipFile(path, "x") as archive:
        for name in sorted([*members, "world.json"]):
            data = encode(world) if name == "world.json" else members[name].read_bytes()
            archive.writestr(ZipInfo(name), data)


def unpack(path, digest, folder, privileged):
    import numpy as np
    import plant as P

    require(sha(path) == digest, "package digest mismatch")
    with ZipFile(path) as archive:
        world = json.loads(archive.read("world.json"))
        spec = world["spec"]
        n = len(spec["stamps"])
        require(n > 0 and n == len(spec["angles"]), "frame count")
        pose_name = "calibration/endoscope_pose.json"
        public = {
            "request.json",
            "calibration/motors.csv",
            pose_name,
            "calibration/endoscope/frames.csv",
        }
        public.update(
            f"calibration/endoscope/{side}/{i:05d}.jpg"
            for side in ("left", "right")
            for i in range(n)
        )
        require(
            archive.namelist() == sorted(public | {"world.json"}), "package members"
        )
        pose = json.loads(archive.read(pose_name))
        require(
            set(pose) == {"R_left_camera", "p_left_camera", "frame", "units"},
            "public pose schema",
        )
        req = json.loads(archive.read("request.json"))
        require(
            req["dt_s"] == P.DT
            and req["columns"] == ["pitch", "yaw", "grip"]
            and set(req) == {"dt_s", "columns", "episodes"},
            "request format",
        )
        episodes = []
        for e, run in zip(req["episodes"], world["runs"], strict=True):
            require(
                set(e) == {"id", "desired"} and e["id"] == run["id"], "request order"
            )
            pyg = np.array(e["desired"], dtype=float)
            require(
                pyg.shape == (4000, 3) and np.isfinite(pyg).all(), "trajectory size"
            )
            episodes.append(dict(run, pyg=pyg))
        require(len(episodes) == len({e["id"] for e in episodes}) == 6, "episode count")
        folder.mkdir(mode=0o700)
        for name in sorted(public):
            dst = folder / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            if name == pose_name and privileged:
                pose["oracle_extrinsics"] = dict(
                    R_left_camera=spec["R"], p_left_camera=spec["pos"]
                )
                dst.write_text(json.dumps(pose))
            else:
                dst.write_bytes(archive.read(name))
            dst.chmod(0o644)
    for d in folder.rglob("*"):
        if d.is_dir():
            d.chmod(0o755)
    return dict(
        inst=P.Instrument(**world["instrument"]),
        rec={"end": world["end"]},
        episodes=episodes,
    )


def stage(base, records, work, privileged):
    require(
        len(records) == 8 and len({r["sha256"] for r in records}) == 8,
        "incomplete panel",
    )
    cases, folders = [], []
    for i, record in enumerate(records):
        folder = Path(work) / f"instrument_{i}"
        cases.append(unpack(base / f"{i}.zip", record["sha256"], folder, privileged))
        folders.append(str(folder))
    os.chmod(work, 0o711)
    return cases, folders
