"""The station's data sheet as the engineer is given it: ``site/datasheet.md`` below a folder.

    python -m mstwin.datasheet <folder> [--station-config F]
        writes <folder>/site/datasheet.md (F: the station's configuration, default the station package's; give the
        hidden table's build the same F, or neither)
    python -m mstwin.datasheet --compare <hidden dir> <data sheet file>
        a step of the task's build: reads the tolerances the data sheet PRINTS (the conveyor's installation
        tolerance, each fixed camera's position and angle tolerance and the focal tolerance) and compares each with
        the hidden table's (``twin/station_data.json``: ``conveyor_tolerance``, ``cameras.<name>.tolerance``,
        ``focal_rel``). Exit 0 when every one is printed and states the table's value exactly; 1 on a difference or
        a tolerance the text does not print (one line per difference on stderr, a JSON summary on stdout); 2 on a
        usage error or a file that cannot be read.

The text is the one the survey pack carries as ``station_datasheet.md`` (survey.datasheet_markdown of
datasheet.json): the conveyor's and the cameras' product data. Nothing of the station as installed is read."""

from __future__ import annotations

import json
import os
import re
import sys

REL = os.path.join("site", "datasheet.md")
NUM = r"([0-9]+(?:\.[0-9]+)?)"
# the conveyor's row as survey.tolerance_words prints it
CONVEYOR_ROW = re.compile(r"^\| installation tolerance of the conveyor \| within " + NUM + r" across the belt \(S x\), "
                          + NUM + r" along it \(S y\), " + NUM + r" in height and " + NUM + r" deg in heading, either "
                          r"way \|$", re.M)
# a camera's row of the cameras' table: its tolerance column "<position m>, <angle> deg, focal <percent> %"
CAMERA_TOL = re.compile(NUM + r", " + NUM + r" deg, focal " + NUM + r" %")
CAMERAS = ("infeed", "head")


def write(folder, station_config=None):
    """Write ``<folder>/site/datasheet.md``; returns its path. The text is made before anything is written: a
    generation that fails (no station configuration, no tolerance in it) leaves no file and no folder behind.
    ``station_config``: the station's configuration file (default the station package's; read by
    ``truth.read_station_config``, the reader the hidden table's build uses)."""
    from .survey import datasheet_markdown, load_datasheet
    text = datasheet_markdown(load_datasheet(station_config=station_config))
    path = os.path.join(folder, REL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path


def printed_tolerances(text: str) -> dict:
    """The tolerances as the data sheet's text prints them: {"conveyor": {across_m, along_m, height_m, yaw_deg},
    "cameras": {name: {position_m, angle_deg, focal_rel}}}, each value the printed figure as written (a string);
    a tolerance the text does not print (or prints twice) is missing from the result."""
    out = {"conveyor": {}, "cameras": {}}
    rows = CONVEYOR_ROW.findall(text)
    if len(rows) == 1:
        out["conveyor"] = dict(zip(("across_m", "along_m", "height_m", "yaw_deg"), rows[0]))
    for name in CAMERAS:
        found = []
        for line in text.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("|") and cells and cells[0] == name:
                found += [m.groups() for c in cells for m in [CAMERA_TOL.fullmatch(c)] if m]
        if len(found) == 1:
            p, a, f = found[0]
            out["cameras"][name] = {"position_m": p, "angle_deg": a, "focal_rel": f}
    return out


def _states(printed: str, value: float, scale: float = 1.0) -> bool:
    """Does the printed figure state ``value`` exactly (``scale``: the unit the text prints it in, 100 for %)?"""
    try:
        v = float(value) * scale
    except (TypeError, ValueError):
        return False
    return abs(float(printed) - v) <= 1e-9 * max(1.0, abs(v))


def compare(table: dict, text: str) -> list:
    """Every difference between the tolerances the data sheet prints and the hidden table's (empty: none)."""
    got = printed_tolerances(text)
    diffs = []
    want = table.get("conveyor_tolerance") or {}
    for k in ("across_m", "along_m", "height_m", "yaw_deg"):
        if k not in got["conveyor"]:
            diffs.append("the conveyor's %s: not printed" % k)
        elif k not in want:
            diffs.append("the conveyor's %s: not in the hidden table" % k)
        elif not _states(got["conveyor"][k], want[k]):
            diffs.append("the conveyor's %s: printed %s, the hidden table's %r" % (k, got["conveyor"][k], want[k]))
    for name in CAMERAS:
        cam = (table.get("cameras") or {}).get(name) or {}
        tol = dict(cam.get("tolerance") or {}, focal_rel=table.get("focal_rel"))
        pr = got["cameras"].get(name)
        if pr is None:
            diffs.append("the %s camera's tolerance: not printed" % name)
            continue
        for k, scale in (("position_m", 1.0), ("angle_deg", 1.0), ("focal_rel", 100.0)):
            if tol.get(k) is None:
                diffs.append("the %s camera's %s: not in the hidden table" % (name, k))
            elif not _states(pr[k], tol[k], scale):
                diffs.append("the %s camera's %s: printed %s%s, the hidden table's %r" % (
                    name, k, pr[k], " %" if scale != 1.0 else "", tol[k]))
    return diffs


def compare_files(hidden_dir: str, datasheet_file: str) -> list:
    from .truth import TABLE_REL
    with open(os.path.join(hidden_dir, TABLE_REL)) as fh:
        table = json.load(fh)
    with open(datasheet_file, encoding="utf-8") as fh:
        text = fh.read()
    return compare(table, text)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["--compare"]:
        if len(argv) != 3:
            print("usage: python -m mstwin.datasheet --compare <hidden dir> <data sheet file>", file=sys.stderr)
            return 2
        try:
            diffs = compare_files(argv[1], argv[2])
        except (OSError, ValueError) as exc:
            print("cannot read: %s" % exc, file=sys.stderr)
            return 2
        for d in diffs:
            print("DIFFERENCE %s" % d, file=sys.stderr)
        print(json.dumps({"compared": "the data sheet's printed tolerances against the hidden table's",
                          "differences": len(diffs)}, sort_keys=True))
        return 1 if diffs else 0
    station_config = None
    if "--station-config" in argv:
        i = argv.index("--station-config")
        if i + 1 >= len(argv):
            print("usage: python -m mstwin.datasheet <folder> [--station-config F]", file=sys.stderr)
            return 2
        station_config = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if len(argv) != 1 or argv[0].startswith("-"):
        print("usage: python -m mstwin.datasheet <folder> [--station-config F]", file=sys.stderr)
        return 2
    print(write(argv[0], station_config))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
