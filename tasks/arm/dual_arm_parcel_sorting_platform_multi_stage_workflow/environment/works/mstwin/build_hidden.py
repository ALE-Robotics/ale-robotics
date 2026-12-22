"""The hidden part of stage 06, written once when the task is built:

    python -m mstwin.build_hidden <secret file> <out dir> [--station-config F] [--site-public F] [--datasheet F]
                                  [--installation-variant N --record <record dir>]

  <out>/twin/station_data.json        the station's DRAWING (the table gate 06 and the survey read): the conveyor
                                      block, the hardware boxes, the head camera's bracket, the lines, the two fixed
                                      cameras' drawings and tolerances, the conveyor's installation tolerance, the bay,
                                      the floor plate, the published keep-outs (install boxes and structure volumes,
                                      with their kind)
  <out>/station/station_config.json   ``installation.cameras.{infeed, head}``: the fixed cameras' installed errors
                                      against their drawings, and ``installation.conveyor`` = {"d_xyz_m": [dx, dy,
                                      dz], "d_yaw_deg"}: the conveyor's rigid placement error against its drawing
                                      about its own centre, both drawn from the task secret (merged into the file
                                      when it is there: every other key of the file is kept); the station cell reads
                                      the same block
  <out>/twin/gate06.json              the gate's wall guard on its parser child (the published limits are the
                                      contract's)
  <out>/twin/installation_record.json the record's digest file (the installation of record only): the sha256 of
                                      the installation block it wrote and of the two other files; it marks the
                                      folder of record, and no variant is ever written into a folder that holds it

The station's numbers come from the station cell's configuration (``--station-config``, default the station
package beside this one), the published site description (``--site-public``, default the same package's) and the
drawings of the data sheet; the installation is the keyed draw of ``truth.camera_installation`` under the secret
(a file of 64 hex digits) and the conveyor's is the keyed draw of ``truth.conveyor_installation`` inside the
installation tolerance the station's configuration publishes (``installation_tolerance.conveyor``: its one source;
a configuration without it is refused, exit 3). The build is refused (exit 3) when the site description holds no
keep-out of kind ``structure`` (the gate requires and grades around them). Nothing it writes is in the package
folder.

``--installation-variant N --record <record dir>`` (N one of ``DIFFERENTIAL_VARIANTS`` = 1, 2; default 0, the
installation of record): the folder of record for another installation of the same station, for the differential
check of everything the agent reads. ``<out>`` is absent or empty: the command copies the record's folder into it
(every file, the other packages' included, but the record's digest file) and writes the variant there; a non-empty
``<out>`` is accepted only when it is such a copy already. Before anything is written the command checks the
record's folder against its digest file (the installation block by ``installation_sha256``; the drawing table and
the gate's file by ``files_sha256``) and then builds, in memory, the table and the gate's file it would write from
its own ``--station-config``, ``--site-public`` and ``--datasheet``: their bytes must be the record's, and the
installation of record drawn under its secret must be the record's installation. Refused (exit 2, nothing written):
``<out>`` that is the record's folder, lies inside it or holds it; ``<out>`` that holds the record's digest file; a
``<record dir>`` without the digest file, whose installation is not the one the digest file names, or whose table or
gate file is not the one it names; inputs that would give a table or a gate file other than the record's (the
message names the record's file that would differ and the three inputs); a secret other than the record's; a
variant without ``--record``. Only the installation block differs (every camera's error and the conveyor's
placement, drawn under the counters of ``truth.camera_installation`` / ``truth.conveyor_installation`` with
``"variant", N``: 1 every sign opposite to the record's, 2 the record's signs and every size in the other half of
its window); ``station_data.json`` and ``gate06.json`` are byte-equal with the record's.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys

import numpy as np

from .truth import (STATION_CONFIG_REL, TABLE_REL, VARIANTS, MissingTolerance, camera_installation,
                    conveyor_installation, conveyor_tolerance, read_station_config, station_config_path)

__all__ = ["build_table", "write_hidden", "GATE_CONFIG_REL", "INSTALLATION_DRAW", "GATE_LIMITS", "NoStructureVolumes",
           "RECORD_FORMAT", "RECORD_FILES", "GATE_FORMAT",
           "INSTALLATION_KEYS", "DIFFERENTIAL_VARIANTS", "NotACopy", "RECORD_REL", "installation_digest"]

HERE = os.path.dirname(os.path.abspath(__file__))
SIBLING = os.path.join(os.path.dirname(HERE), "msstation")
GATE_CONFIG_REL = os.path.join("twin", "gate06.json")
# the record's digest file: written with the installation of record only; a variant never goes into a folder holding it
RECORD_REL = os.path.join("twin", "installation_record.json")
RECORD_FORMAT = "mstwin-installation-record/1"
# the files the record's digest file names by their sha256 (``files_sha256``): a variant writes the same bytes
RECORD_FILES = (TABLE_REL, GATE_CONFIG_REL)
GATE_FORMAT = "mstwin-gate06/1"
# each installed error is at least this share of its tolerance (so the drawing never stands in for the camera)
INSTALLATION_DRAW = {"angle_share": [0.55, 0.95], "position_share": [0.4, 0.9], "focal_share": [0.3, 0.9]}
# the wall-clock guard on one run of the parser child (a fault of the works when it ends a run): six times the
# contract's CPU limit, so that a child that keeps inside its CPU seconds on a loaded host is never ended by it
GATE_LIMITS = {"child_wall_guard_s": 1440.0}
# the key paths of station/station_config.json this tool writes: the only ones an installation variant changes
INSTALLATION_KEYS = ("installation.cameras.infeed", "installation.cameras.head", "installation.conveyor")
# the installation variants the build's differential check compares with the record (each on a copy of its folder)
DIFFERENTIAL_VARIANTS = tuple(v for v in VARIANTS if v)


class NotACopy(ValueError):
    """An installation variant refused: no record's folder named, a record's folder that is not one (no digest file,
    or an installation other than the one it names), or a target that is the record's folder, lies inside it, holds
    it, holds the record's digest file, or is a non-empty folder that is not a copy of the record's."""


class NoStructureVolumes(ValueError):
    """The site description holds no structure keep-out (the gate cannot be built on it)."""
FLOOR_PLATE_THICKNESS_M = 0.01


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _xyaxes(T):
    """MuJoCo ``xyaxes`` of a camera pose T_S_cam (OpenCV axes)."""
    R = np.asarray(T, float)[:3, :3]
    x, y = R[:, 0], -R[:, 1]
    return [float(v) for v in np.concatenate([x, y])]


def build_table(station_config: dict, site_public: dict, datasheet: dict, dev_structure_volumes=()) -> dict:
    """The drawing table from the station cell's configuration, the published site description and the data
    sheet's drawings. ``dev_structure_volumes``: structure volumes to use in place of the site description's (a
    development switch for tests while the site description does not hold them)."""
    w, line, cams = station_config["world"], station_config["line"], station_config["cameras"]
    tol = cams["installation_tolerance"]
    speeds = [v for rng in line["shifts"]["belt_speed_classes"].values() for v in rng]
    cameras = {}
    for name in ("infeed", "head"):
        c = cams["list"][name]
        T = datasheet["camera_drawings"][name]["T_S_cam"]
        cameras[name] = {"size": [int(v) for v in c["size"]], "fovy_deg": float(c["fovy_deg"]),
                         "depth_range_m": [float(v) for v in c["depth_range_m"]],
                         "drawing": {"pos": [float(r[3]) for r in T[:3]], "xyaxes": _xyaxes(T)},
                         "tolerance": {"position_m": float(tol[name]["position_m"]),
                                       "angle_deg": float(tol[name]["angle_deg"])}}
    bay, plate = site_public["robot_bay"], site_public["mounting_plate"]
    def entry(k, kind):
        return {"name": str(k["name"]), "kind": kind, "centre": [float(v) for v in k["centre"]],
                "half_size": [float(v) for v in k["half_size"]], "what": str(k.get("what", ""))}

    keep = [entry(k, str(k.get("kind", "install"))) for k in site_public.get("keep_outs", [])]
    if dev_structure_volumes:
        keep = [k for k in keep if k["kind"] != "structure"] + [entry(k, "structure") for k in dev_structure_volumes]
    if not any(k["kind"] == "structure" for k in keep):
        raise NoStructureVolumes("the site description holds no keep-out of kind structure: gate 06 is not built")
    hc = w["head_camera"]
    return {"format": "mstwin-station/2",
            "note": "the station's drawing (works side only), frame S; how it stands as installed is the "
                    "installation block of station/station_config.json",
            "conveyor_tolerance": conveyor_tolerance(station_config),
            "station": dict(w["station"]),
            "hardware_boxes": [[str(n), [float(v) for v in c], [float(v) for v in h]] for n, c, h in w["hardware_boxes"]],
            "head_camera": {"pos": list(hc["pos"]), "xyaxes": list(hc["xyaxes"]), "housing": dict(hc["housing"]),
                            "rod": dict(hc["rod"]) if hc.get("rod") else None},
            "lines": {"set_down_y": [float(v) for v in line["shifts"]["set_down_y"]],
                      "indexing_zone_y": [float(v) for v in line["indexing_zone_y"]],
                      "scan_y": float(w["scan_y"]), "exit_y": float(w["exit_y"])},
            "cameras": cameras,
            "focal_rel": float(tol["focal_rel"]),
            "installation_draw": json.loads(json.dumps(INSTALLATION_DRAW)),
            "belt": {"speed_range_m_s": [min(speeds), max(speeds)], "modes": ["running", "indexing"],
                     "travel": [0.0, 1.0, 0.0]},
            "bay": {"x": list(bay["x"]), "y": list(bay["y"]), "z": list(bay["z"])},
            "floor_plate": {"x": list(plate["x"]), "y": list(plate["y"]), "thickness_m": FLOOR_PLATE_THICKNESS_M},
            "keep_outs_published": keep}


def _json_bytes(obj) -> bytes:
    """The bytes of a file this tool writes for ``obj`` (``_atomic_json``)."""
    return json.dumps(obj, indent=1, sort_keys=True).encode("ascii")


def _atomic_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(_json_bytes(obj))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def installation_digest(cfg: dict) -> str:
    """sha256 of a station configuration's installation block (keys sorted, no spaces)."""
    blob = json.dumps(cfg.get("installation"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def _files_below(root):
    out = []
    for r, ds, fs in os.walk(root):
        ds.sort()
        for f in sorted(fs):
            out.append(os.path.relpath(os.path.join(r, f), root))
    return out


def _inside(a, b) -> bool:
    """Is path ``a`` the folder ``b`` or below it (by real path)?"""
    a, b = os.path.realpath(a), os.path.realpath(b)
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def _check_record(record):
    """The record's folder: it holds the record's digest file (``RECORD_FORMAT``), the installation the file names
    (``installation_sha256``) and the files it names by their sha256 (``files_sha256``: exactly ``RECORD_FILES``).
    Returns (the digest file's object, the record's station configuration)."""
    rp = os.path.join(record, RECORD_REL)
    cp = os.path.join(record, STATION_CONFIG_REL)
    if not (os.path.isfile(rp) and os.path.isfile(cp)):
        raise NotACopy("the record's folder holds no record's digest file (%s) or no %s" % (RECORD_REL,
                                                                                         STATION_CONFIG_REL))
    try:
        with open(rp) as fh:
            rec = json.load(fh)
        with open(cp) as fh:
            cfg = json.load(fh)
    except ValueError:
        raise NotACopy("the record's digest file (%s) or its %s is not JSON" % (RECORD_REL, STATION_CONFIG_REL))
    if not isinstance(cfg, dict):
        raise NotACopy("the record's %s is not an object" % STATION_CONFIG_REL)
    if not isinstance(rec, dict) or rec.get("format") != RECORD_FORMAT:
        raise NotACopy("the record's digest file (%s) is not of the format %s" % (RECORD_REL, RECORD_FORMAT))
    if rec.get("installation_sha256") != installation_digest(cfg):
        raise NotACopy("the record's folder holds an installation other than the one its digest file names")
    files = rec.get("files_sha256")
    if not isinstance(files, dict) or sorted(files) != sorted(RECORD_FILES):
        raise NotACopy("the record's digest file does not name the files %s" % ", ".join(RECORD_FILES))
    for rel in RECORD_FILES:
        p = os.path.join(record, rel)
        if not os.path.isfile(p) or _sha(p) != files[rel]:
            raise NotACopy("the record's %s is not the file its digest file names" % rel)
    return rec, cfg


def _check_inputs(record, built, drawn, inputs):
    """A variant's own inputs against the record's folder (checked first by ``_check_record``): ``built`` {relative
    path: object} the files the variant would write from its inputs, each to be byte-equal with the record's
    ``files_sha256``; ``drawn`` {key path of ``INSTALLATION_KEYS``: value} the installation of record drawn under the
    variant's secret, to be the record's; ``inputs`` the three files the table was built from (for the message)."""
    rec, cfg = _check_record(record)
    named = "built from --station-config %s, --site-public %s, --datasheet %s" % inputs
    for rel in RECORD_FILES:
        if hashlib.sha256(_json_bytes(built[rel])).hexdigest() != rec["files_sha256"][rel]:
            raise NotACopy("the variant's inputs give a %s other than the record's (%s): a variant is built from "
                           "the record's inputs" % (rel, named))
    for key, value in drawn.items():
        have = cfg
        for part in key.split("."):
            have = have.get(part) if isinstance(have, dict) else None
        if json.loads(json.dumps(value)) != have:
            raise NotACopy("the record's installation (%s, %s) is not the one drawn under this secret: a variant is "
                           "built under the record's secret" % (STATION_CONFIG_REL, key))


def _variant_target(record, out):
    """Make ``out`` a copy of the record's folder (every file but the record's digest file), or check that it is one;
    nothing is written when a check fails."""
    if not record:
        raise NotACopy("an installation variant names the record's folder (--record)")
    _check_record(record)
    if os.path.exists(out) and not os.path.isdir(out):
        raise NotACopy("the variant's folder is not a folder")
    if _inside(out, record) or _inside(record, out):
        raise NotACopy("the variant's folder is the record's folder, lies inside it or holds it")
    if os.path.exists(os.path.join(out, RECORD_REL)):
        raise NotACopy("the variant's folder holds the record's digest file (%s)" % RECORD_REL)
    want = [r for r in _files_below(record) if r != RECORD_REL]
    if os.path.isdir(out) and os.listdir(out):
        have = _files_below(out)
        if have != want:
            raise NotACopy("the variant's folder is not empty and not a copy of the record's folder")
        for rel in want:
            if rel != STATION_CONFIG_REL and _sha(os.path.join(out, rel)) != _sha(os.path.join(record, rel)):
                raise NotACopy("the variant's folder is not empty and not a copy of the record's folder")
        with open(os.path.join(out, STATION_CONFIG_REL)) as fh:
            a = json.load(fh)
        with open(os.path.join(record, STATION_CONFIG_REL)) as fh:
            b = json.load(fh)
        a.pop("installation", None), b.pop("installation", None)
        if a != b:
            raise NotACopy("the variant's folder is not empty and not a copy of the record's folder")
        return
    skip = os.path.join(record, os.path.dirname(RECORD_REL))

    def ignore(folder, names):
        if os.path.realpath(folder) == os.path.realpath(skip):
            return [n for n in names if n == os.path.basename(RECORD_REL)]
        return []

    shutil.copytree(record, out, symlinks=True, ignore=ignore, dirs_exist_ok=True)


def write_hidden(secret: bytes, out: str, station_config: str | None = None, site_public: str | None = None,
                 datasheet: str | None = None, dev_structure_volumes: str | None = None,
                 installation_variant: int = 0, record: str | None = None) -> dict:
    """Write the hidden files into ``out``; returns {relative path: sha256}. ``dev_structure_volumes``: a file
    {"keep_outs": [...]} whose volumes stand in for the site description's structure keep-outs (development
    switch for tests; the task's build never passes it). ``installation_variant`` 1 or 2 (``DIFFERENTIAL_VARIANTS``)
    with ``record`` the record's folder: ``out`` becomes a copy of it (every file but the record's digest file) with
    another installation of the same station (only ``INSTALLATION_KEYS`` of the station configuration differ from
    the record's); refused (``NotACopy``, nothing written) as the module's text says. The installation of record
    (variant 0) also writes the record's digest file ``RECORD_REL``. The station's configuration is read by
    ``truth.read_station_config``, the reader the data sheet uses."""
    sp_path = site_public or os.path.join(SIBLING, "site_public.json")
    ds_path = datasheet or os.path.join(HERE, "datasheet.json")
    sc = read_station_config(station_config)
    with open(sp_path) as fh:
        sp = json.load(fh)
    with open(ds_path) as fh:
        ds = json.load(fh)
    extra = []
    if dev_structure_volumes:
        with open(dev_structure_volumes) as fh:
            extra = json.load(fh)["keep_outs"]
    cfg_path = os.path.join(out, STATION_CONFIG_REL)
    table = build_table(sc, sp, ds, extra)
    gate = dict(GATE_LIMITS, format=GATE_FORMAT)
    inst = camera_installation(secret, table, variant=installation_variant)
    conveyor = conveyor_installation(secret, conveyor_tolerance(sc), variant=installation_variant)
    if installation_variant:
        if not record:
            raise NotACopy("an installation variant names the record's folder (--record)")
        own = camera_installation(secret, table)
        drawn = {"installation.cameras.infeed": own["infeed"], "installation.cameras.head": own["head"],
                 "installation.conveyor": conveyor_installation(secret, conveyor_tolerance(sc))}
        _check_inputs(record, {TABLE_REL: table, GATE_CONFIG_REL: gate}, drawn,
                      (station_config_path(station_config), sp_path, ds_path))
        _variant_target(record, out)
    _atomic_json(os.path.join(out, TABLE_REL), table)
    cfg = {}
    if os.path.isfile(cfg_path):
        with open(cfg_path) as fh:
            cfg = json.load(fh)
    cfg.setdefault("installation", {}).setdefault("cameras", {})
    for name in ("infeed", "head"):
        cfg["installation"]["cameras"][name] = inst[name]
    cfg["installation"]["conveyor"] = conveyor
    _atomic_json(cfg_path, cfg)
    _atomic_json(os.path.join(out, GATE_CONFIG_REL), gate)
    rels = (TABLE_REL, STATION_CONFIG_REL, GATE_CONFIG_REL)
    if not installation_variant:
        _atomic_json(os.path.join(out, RECORD_REL),
                     {"format": RECORD_FORMAT, "installation_sha256": installation_digest(cfg),
                      "files_sha256": {rel: _sha(os.path.join(out, rel)) for rel in RECORD_FILES}})
        rels = rels + (RECORD_REL,)
    return {rel: _sha(os.path.join(out, rel)) for rel in rels}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mstwin.build_hidden")
    ap.add_argument("secret_file")
    ap.add_argument("out_dir")
    ap.add_argument("--station-config", default=None)
    ap.add_argument("--site-public", default=None)
    ap.add_argument("--datasheet", default=None)
    ap.add_argument("--installation-variant", type=int, default=0, metavar="N",
                    help="another installation of the same station (N in %s) in <out_dir>, a copy of the record's "
                         "folder (--record) made by this command: only the installation block differs"
                         % ", ".join(str(v) for v in DIFFERENTIAL_VARIANTS))
    ap.add_argument("--record", default=None, metavar="DIR", help="the record's folder (with a variant)")
    a = ap.parse_args(argv)
    if a.installation_variant not in VARIANTS:
        print("--installation-variant is one of %s" % ", ".join(str(v) for v in VARIANTS), file=sys.stderr)
        return 2
    if a.record and not a.installation_variant:
        print("--record goes with --installation-variant N", file=sys.stderr)
        return 2
    with open(a.secret_file) as fh:
        secret = bytes.fromhex(fh.read().strip())
    if len(secret) != 32:
        print("the secret file holds 64 hex digits", file=sys.stderr)
        return 2
    try:
        digests = write_hidden(secret, a.out_dir, a.station_config, a.site_public, a.datasheet,
                               installation_variant=a.installation_variant, record=a.record)
    except NotACopy as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (NoStructureVolumes, MissingTolerance) as exc:
        print(str(exc), file=sys.stderr)
        return 3
    print(json.dumps({"written": digests}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
