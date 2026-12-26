"""The audit of published numbers against graded ones (works side: it reads the station as installed). A tool of
review, not a step of the task's build: the build's check of what the agent reads is differential (the payload, the
instruction and the survey pack made under the installation of record and under each variant of
``build_hidden.DIFFERENTIAL_VARIANTS`` must be equal, the survey's pictures aside); this audit reads the documents by
value against one installation's truths and keeps no list of record.

Every document the agent is given is collected through each package's ``AGENT_FILES.txt`` (what a package generates
is generated into a folder of the caller's), with the instruction, the files the works deliver to
``works/<stage-key>/`` in a session and the replies of the facilities' public calls. Two readings of them:

  by value    every number of every document, read as metres and as millimetres (and as centimetres where "cm"
              follows it), is compared with every graded quantity: a number within a quantity's zero band is a hit,
              whatever words stand around it. A coincidence is admitted only by a reviewed list (``--allow``: the
              document, the number, how it is read, the quantity it happens to equal, a pattern of its line or key
              path, the reason).
  estimators  for each quantity gate 06 grades, the estimates a reader can make from published numbers alone,
              defined by the documents' own words, never by the truth:
    stated      a length on a line (or under a JSON key) whose words name the quantity (the belt's top or height, an
                edge, the far rail, a guide, the lip, a leg, the infeed camera's rod or housing, a zone, the scan line)
    chains      a belt edge from a stated centre line and half a stated belt width; a rail's, a guide's or the lip's
                top from an estimate of the belt's top and a stated height above the belt; a face from an estimated
                edge and a stated offset outside the edge; the belt's top from two lines of one document that each
                hold a position (a bracketed x, y, z) and one other length h (a palm placed at a share f of a
                carton's height on the belt: z = b + f h through both lines, 0 <= f <= 1, gives b)
              A quantity is computable from the documents when one of its estimates lies within the item's zero band.

What the estimators read: lines that carry a length unit or a position in S; table rows of a document that states its
unit once (a line "Units: metres ...") or whose column header names it ("(m)", "(mm)"), a column of another unit
("(deg)", "(px)", ...) aside; every number of a JSON file with its key path and the strings of its object as context
(an object that holds a position and a length in its strings is a row of the two-lines estimator). The reading by
value takes every number of every text file (JSON by its values, with the key path as context). Mesh files are
geometry and are not read.

    python -m mstwin.docaudit <hidden dir> <out json> [--given <folder>] [--pack <survey pack>]
                              [--works-config <works.json>] [--instruction <instruction.md>]
                              [--delivered <session folder>...] [--extra <doc or folder>...]
                              [--asset <name>=<folder>...] [--allow <list> | --make-allow <places> --allow-out F]
                              [--allow-missing] [--only]

``--only``: read the ``--extra`` documents alone (no manifest, no instruction or session folder is asked for).

Exit status: 0 when no number lies within a zero band beyond the list given and no graded quantity is computable;
1 on a hit; 3 when a listed document could not be read or generated or a required input is missing (unless
--allow-missing); 2 on a usage error. One line is printed per hit and per missing document.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG_ROOT = os.path.dirname(HERE)
# the files read as documents (mesh files are geometry, not text: they are not read)
TEXT_EXT = (".md", ".txt", ".json", ".py", ".xml", ".csv", ".yaml", ".yml", ".toml", ".cfg", ".sh", ".html")
_LEN = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)(?:\s*(mm|cm|m)\b(?!/))?")
# a bare number followed by a unit that is not a length
_OTHER_UNIT = re.compile(r"\s*(deg|degrees?|px|pixels?|%|s\b|ms\b|kg|g\b|n\b|nm\b|hz|fps|rad|v\b|a\b|w\b|mib|gib|"
                         r"bytes|m/s|mm/s|x\b|times)", re.I)
# a document that states its length unit once (the data sheet: "Units: metres, seconds, degrees where stated")
_UNIT_STATED = re.compile(r"\bunits?\s*[:=]?\s*(are\s+|in\s+)?(metres|meters|m\b)|\blengths? (are )?in (metres|meters)\b",
                          re.I)
_HEAD_UNIT = re.compile(r"\((mm|cm|m|deg|degrees|px|s|kg|n|nm|m/s|hz|%)\)", re.I)
_TRIPLE = re.compile(r"\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\]")
_CLAUSE = re.compile(r"(?<=[a-z\)])\. |; |\(\w+\)\s")
_UNIT_LINE = re.compile(r"(\d\s*(mm|cm|m)\b)|\(S\)|p_S|\bin S\b|metres|meters")


# ------------------------------------------------------------------------------------------------ the quantities
def envelope_reach(tr):
    """{quantity: m}: how far an installation the build can draw may move each graded quantity from the drawing (the
    conveyor's shares of its published tolerance, its heading's lever at the part, the infeed camera's position
    share): an audit with every zero band widened by it (``quantities(..., envelope=True)`` on the drawing) finds
    every number that lies within a zero band of the station under SOME secret."""
    from .truth import CONVEYOR_SHARE, MissingTolerance
    tol = tr.data.get("conveyor_tolerance")
    if not tol:
        raise MissingTolerance("the drawing table holds no conveyor_tolerance (written from the station's "
                               "configuration by build_hidden)")
    ac = CONVEYOR_SHARE["across_m"][1] * tol["across_m"]
    al = CONVEYOR_SHARE["along_m"][1] * tol["along_m"]
    ht = CONVEYOR_SHARE["height_m"][1] * tol["height_m"]
    yaw = math.radians(CONVEYOR_SHARE["yaw_deg"][1] * tol["yaw_deg"])
    cam = tr.cameras["infeed"]["tolerance"]["position_m"] * float(tr.data["installation_draw"]["position_share"][1])
    B = {n: (c, hh) for n, c, hh in tr.boxes}

    def lever(n):
        return abs(float(B[n][0][1])) + float(B[n][1][1]) if n in B else 1.3

    out = {"belt_top_z": ht, "belt_near_edge_x": ac + math.sin(yaw) * 1.3, "belt_far_edge_x": ac + math.sin(yaw) * 1.3,
           "far_rail_face_x": ac + math.sin(yaw) * lever("belt_rail_far"),
           "near_guide_face_x": ac + math.sin(yaw) * lever("belt_rail_near_up"),
           "lip_face_x": ac + math.sin(yaw) * lever("belt_lip_near_up")}
    for k in ("infeed_housing_x_face", "infeed_housing_y_face", "infeed_housing_bottom_z"):
        out[k] = cam
    for k in ("set_down_zone_start_y", "set_down_zone_end_y", "indexing_zone_start_y", "indexing_zone_end_y",
              "scan_line_y"):
        out[k] = al + 0.25 * math.sin(yaw)
    out["leg"] = al + math.sin(yaw) * 0.1
    return out


def quantities(tr, envelope=False):
    """{quantity: {"item", "band" (the BANDS key), "truth" (m), "zero_band" (m)}} of what gate 06 grades, on the station
    as installed (an edge where it meets S y = 0, a face across the belt at its part's middle along the travel).
    ``envelope``: on the drawing, every zero band widened by how far an installation may move the quantity
    (``envelope_reach``)."""
    from . import gate06 as G
    if envelope:
        from .truth import drawing_truth
        reach = envelope_reach(tr)
        q = quantities(drawing_truth(tr))
        for k, v in q.items():
            v["zero_band"] = round(v["zero_band"] + reach["leg" if k.startswith("leg_") else k], 9)
            v["envelope"] = True
        return q
    B = {n: (c, hh) for n, c, hh in tr.boxes}

    def face(n, k, sg):
        c, hh = B[n]
        return float(c[k]) + sg * float(hh[k])

    q = {"belt_top_z": ("belt_plane", "belt_plane", tr.belt_top),
         "belt_near_edge_x": ("belt_near_edge", "belt_near_edge", tr.belt_edge_x(-1.0, 0.0)),
         "belt_far_edge_x": ("belt_far_edge", "belt_far_edge", tr.belt_edge_x(1.0, 0.0)),
         "far_rail_face_x": ("far_rail", "far_rail_face", face("belt_rail_far", 0, -1)),
         "near_guide_face_x": ("near_guides", "near_guide_face", face("belt_rail_near_up", 0, 1)),
         "lip_face_x": ("lip", "lip_face", face("belt_lip_near_up", 0, 1)),
         "infeed_housing_x_face": ("infeed_mount", "infeed_mount", face("infeed_camera_body", 0, -1)),
         "infeed_housing_y_face": ("infeed_mount", "infeed_mount", face("infeed_camera_body", 1, -1)),
         "infeed_housing_bottom_z": ("infeed_mount", "infeed_mount", face("infeed_camera_body", 2, -1)),
         "set_down_zone_start_y": ("set_down_zone", "set_down_zone", tr.lines["set_down_y"][0]),
         "set_down_zone_end_y": ("set_down_zone", "set_down_zone", tr.lines["set_down_y"][1]),
         "indexing_zone_start_y": ("indexing_zone", "indexing_zone", tr.lines["indexing_zone_y"][0]),
         "indexing_zone_end_y": ("indexing_zone", "indexing_zone", tr.lines["indexing_zone_y"][1]),
         "scan_line_y": ("scan_line", "scan_line", tr.lines["scan_y"])}
    for i in G.graded_legs(tr):
        q["leg_%d_y_face" % i] = ("legs", "legs", face("belt_leg_%d_near" % i, 1, -1))
    return {k: {"item": it, "band": b, "truth": round(float(v), 6), "zero_band": float(G.BANDS[b][1])}
            for k, (it, b, v) in q.items()}


# ------------------------------------------------------------------------------------------------ the documents
def import_root(owner):
    """Where a package's modules import from: the package folder when its modules sit one folder down
    (<pkg>/<pkg>/__init__.py), else the packages' folder."""
    inner = os.path.join(PKG_ROOT, owner, owner, "__init__.py")
    return os.path.join(PKG_ROOT, owner) if os.path.isfile(inner) else PKG_ROOT


def manifest_items(owner, text):
    """[(kind, source, destination under given/)] of one AGENT_FILES.txt in its own form: "dest <- src" lines;
    "src -> given/dest ..." lines; columns "src  given/dest  what" (a continued line holds no given/ path); or one
    item a line ("<src> <dest>", "generate <module> <folder> <files...>", "asset <src> <dest>", a lone path). kind:
    file | generate (source "python -m <module> <args>") | asset | empty. A "deliver <src> <stage-key>/<path>" line (a
    file the works hand over when a stage opens) is a file whose destination is works/<stage-key>/<path>."""
    lines = [x.rstrip() for x in text.splitlines()]
    body = [x for x in lines if x.strip() and not x.lstrip().startswith("#")]
    out = []
    if any("<-" in x for x in body):
        for x in body:
            if "<-" in x:
                dest, src = (v.strip() for v in x.split("<-", 1))
                out.append(("generate" if src.startswith("built:") else "file", src, dest))
        return out
    given_tok = re.compile(r"(?:^|\s)given/(\S+)")
    if any("->" in x for x in body) or any(given_tok.search(x) for x in body):
        for x in body:
            src, dest = None, None
            if "->" in x:
                src, rest = (v.strip() for v in x.split("->", 1))
                m = given_tok.search(" " + rest)
                dest = m.group(1) if m else None
            else:
                m = given_tok.search(x)
                if m:
                    src, dest = x[:m.start()].strip(), m.group(1)
            if not dest or not src:
                continue
            if src.startswith("python -m "):
                out.append(("generate", src, dest))
            elif src.startswith("("):
                out.append(("empty", src, dest))
            else:
                out.append(("file", src.split()[0], dest))
        return out
    for x in body:
        parts = x.split()
        if parts[0] == "generate" and len(parts) >= 4:
            for rel in parts[3:]:
                # the files it writes: relative to its folder, or to given/ when they start with the folder
                folder = os.path.normpath(parts[2])
                dest = os.path.normpath(rel) if folder != "." and os.path.normpath(rel).startswith(folder + "/") \
                    else os.path.normpath(os.path.join(parts[2], rel))
                out.append(("generate", "python -m %s %s" % (parts[1], parts[2]), dest))
        elif parts[0] == "asset" and len(parts) == 3:
            out.append(("asset", parts[1], parts[2]))
        elif parts[0] == "deliver" and len(parts) == 3:
            # handed over by the works when a stage opens: lands in works/<stage-key>/...
            out.append(("file", parts[1], "works/" + parts[2]))
        elif len(parts) == 2:
            out.append(("file", parts[0], parts[1]))
        elif len(parts) == 1:
            out.append(("file", parts[0], parts[0]))
    return out


def _gen(argv, owner, timeout_s=600, works_config=None):
    """Run a package's generator (python -m <module> ...) with the package importable (``works_config``: the
    task's works configuration, given to the generators as MSWORKS_CONFIG)."""
    import shutil
    import tempfile
    root = import_root(owner)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join([root, PKG_ROOT]))
    if works_config:
        env["MSWORKS_CONFIG"] = os.path.abspath(works_config)
    # an empty working folder of its own: nothing a library writes there (a simulator's log) lands in a package
    cwd = tempfile.mkdtemp(prefix="mstwin_gen_")
    try:
        p = subprocess.run([sys.executable, "-B"] + argv, cwd=cwd, env=env, timeout=timeout_s,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    finally:
        shutil.rmtree(cwd, ignore_errors=True)
    return p.returncode, p.stderr.decode("utf-8", "replace")[-400:]


def _files(path):
    if os.path.isfile(path):
        return [path] if path.endswith(TEXT_EXT) else []
    out = []
    for root, _d, files in os.walk(path):
        for f in sorted(files):
            if f.endswith(TEXT_EXT):
                out.append(os.path.join(root, f))
    return sorted(out)


def collect(given, pack=None, extra=(), generate=True, works_config=None, assets=None):
    """[{"doc": the destination under given/, "owner", "source", "status" (ok | no_text | missing | not_generated |
    asset), "why", "files"}] of every document the packages list for the agent, every package's manifest read in its
    own form. Generated documents are written below ``given`` (``generate`` False: only listed, status
    ``to_generate``); ``works_config`` is handed to the generators (MSWORKS_CONFIG). An ``asset`` line is read from
    ``assets`` ({name: folder}; this package's asset ``survey`` is ``pack``); an asset with no folder is listed with
    status ``asset`` (not read)."""
    docs = []
    given = os.path.abspath(given)
    assets = dict(assets or {})
    if pack:
        assets.setdefault("survey", pack)

    def add(doc, owner, source, path, status=None, why=""):
        files = _files(path) if path and os.path.exists(path) else []
        st = status or ("ok" if files else ("no_text" if path and os.path.exists(path) else "missing"))
        docs.append({"doc": doc, "owner": owner, "source": source, "status": st, "why": why, "files": files,
                     "path": path})

    def pkg(name):
        return os.path.join(PKG_ROOT, name)

    gens = {}
    for owner in sorted(os.listdir(PKG_ROOT)):
        p = os.path.join(pkg(owner), "AGENT_FILES.txt")
        if not os.path.isfile(p):
            continue
        with open(p) as fh:
            items = manifest_items(owner, fh.read())
        for kind, src, dest in items:
            if kind == "empty":
                continue
            if kind == "asset":
                name = src.strip("/")
                if assets.get(name):
                    add(dest, owner, "the asset " + name, assets[name])
                elif owner == "mstwin" and name == "survey":
                    add(dest, owner, "the survey pack", None, "missing", "no pack given (--pack)")
                else:
                    add(dest, owner, "the asset " + name, None, "asset",
                        "an asset group of the task's build (not in a package; --asset %s=<folder> reads it)" % name)
                continue
            if kind == "generate":
                toks = src.split()
                module = toks[2]
                # the generator's folder argument: the given root ("<given folder>") or the destination's folder
                rest = [t for t in toks[3:]]
                if rest and rest[0].startswith("<") and "given" in " ".join(rest[:2]):
                    folder = given
                elif rest and not rest[0].startswith("<") and not rest[0].startswith("--"):
                    folder = os.path.normpath(os.path.join(given, rest[0]))
                else:
                    folder = os.path.normpath(os.path.join(given, os.path.dirname(dest)))
                argv = ["-m", module, folder]
                key = (owner, tuple(argv))
                if not generate:
                    add(dest, owner, "python -m " + module, None, "to_generate")
                    continue
                if key not in gens:
                    os.makedirs(folder, exist_ok=True)
                    try:
                        gens[key] = _gen(argv, owner, works_config=works_config)
                    except subprocess.TimeoutExpired:
                        gens[key] = (-1, "timed out")
                rc, err = gens[key]
                path = os.path.join(given, dest)
                if not os.path.isfile(path):
                    path = os.path.join(folder, os.path.basename(dest))
                if os.path.isfile(path):
                    add(dest, owner, "python -m " + module, path)
                else:
                    add(dest, owner, "python -m " + module, None, "not_generated",
                        "exit %s: %s" % (rc, err.strip().splitlines()[-1] if err.strip() else "no such file"))
                continue
            cands = [os.path.join(pkg(owner), src), os.path.join(import_root(owner), src), os.path.join(PKG_ROOT, src)]
            found = next((c for c in cands if os.path.exists(c)), cands[0])
            add(dest, owner, src, found)
    docs += extra_docs(extra)
    return docs


def extra_docs(extra):
    """The documents of ``--extra`` paths (files or folders), each named by its base name."""
    docs = []
    for path in extra:
        files = _files(path) if path and os.path.exists(path) else []
        st = "ok" if files else ("no_text" if path and os.path.exists(path) else "missing")
        docs.append({"doc": os.path.basename(path.rstrip("/")) or path, "owner": "extra", "source": path,
                     "status": st, "why": "", "files": files, "path": path})
    return docs


def instruction_doc(path):
    """The task's instruction as a document (``instruction.md``); a path that does not exist is ``missing``."""
    files = _files(path) if path and os.path.isfile(path) else []
    return {"doc": "instruction.md", "owner": "instruction", "source": path,
            "status": "ok" if files else "missing", "why": "" if files else "no such file", "files": files}


def delivered(roots, max_depth=8):
    """[document] of the files the works delivered to ``works/<stage-key>/`` in development sessions: every
    ``home/user/works`` folder below each root (or a root that is such a ``works`` folder itself), each text file a
    document ``works/<stage-key>/<path>`` (one per name and content; a second content of a name carries its digest)."""
    import hashlib
    docs, seen, names = [], set(), set()
    tail = os.sep + os.path.join("home", "user", "works")
    for root in roots:
        root = os.path.abspath(root)
        base = root.count(os.sep)
        for d, sub, _files in os.walk(root):
            if d.count(os.sep) - base >= max_depth:
                sub[:] = []
                continue
            if not (d.endswith(tail) or (d == root and os.path.basename(d) == "works")):
                continue
            sub[:] = []
            for f in _files_below(d):
                rel = os.path.relpath(f, d)
                with open(f, "rb") as fh:
                    h = hashlib.sha256(fh.read(8 << 20)).hexdigest()
                if (rel, h) in seen:
                    continue
                seen.add((rel, h))
                name = "works/" + rel if "works/" + rel not in names else "works/%s [%s]" % (rel, h[:8])
                names.add(name)
                docs.append({"doc": name, "owner": "delivered", "source": d, "status": "ok", "why": "",
                             "files": [f]})
    return docs


def _files_below(d):
    out = []
    for r, _s, files in os.walk(d):
        for f in sorted(files):
            p = os.path.join(r, f)
            if f.endswith(TEXT_EXT) and os.path.isfile(p) and not os.path.islink(p):
                out.append(p)
    return sorted(out)


# ------------------------------------------------------------------------------------------------ numbers
# the words that name each quantity (lower case, on the number's line or in its JSON key path)
WORDS = {"belt_top_z": r"belt('s)? (top|surface|height)|top of the belt|height of the belt|belt_height|belt top",
         "belt_near_edge_x": r"belt('s)? near edge|near edge of the belt|near_edge",
         "belt_far_edge_x": r"belt('s)? far edge|far edge of the belt|far_edge",
         "far_rail_face_x": r"far rail|rail_far",
         "near_guide_face_x": r"near guide|guide",
         "lip_face_x": r"\blip\b",
         "infeed_housing_x_face": r"infeed camera('s)? housing|infeed_camera_body",
         "infeed_housing_y_face": r"infeed camera('s)? housing|infeed_camera_body",
         "infeed_housing_bottom_z": r"infeed camera('s)? housing|infeed_camera_body",
         "set_down_zone_start_y": r"set-?down zone|setdown_zone|set_down_y",
         "set_down_zone_end_y": r"set-?down zone|setdown_zone|set_down_y",
         "indexing_zone_start_y": r"indexing zone|indexing_zone", "indexing_zone_end_y": r"indexing zone|indexing_zone",
         "scan_line_y": r"scan line|scan_line|scan_y", "leg": r"\blegs?\b|leg frame|leg_"}
CENTRE = r"centre line|center line|centre_line|center_x"
WIDTH = r"belt('s)? width|belt width|belt_width|wide belt|belt .{0,20}wide"
ABOVE = r"above the belt"
OUTSIDE = r"outside the belt('s)? edge|outside (each|the) (belt )?edge|beyond (each|the) belt edge"


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _text_lengths(text, ctx_prefix="", bare_unit=None):
    """[(value in m, raw, clause)] of the lengths in one line of text: numbers with a length unit, and (``bare_unit``
    "m" or "mm") bare numbers that no other unit follows."""
    out = []
    for clause in _CLAUSE.split(text):
        for m in _LEN.finditer(clause):
            v, unit = float(m.group(1)), m.group(2)
            if unit is None:
                if bare_unit is None or _OTHER_UNIT.match(clause, m.end()):
                    continue
                unit = bare_unit
            v = v / 1000.0 if unit == "mm" else (v / 100.0 if unit == "cm" else v)
            out.append((v, m.group(0).strip(), (ctx_prefix + clause.strip())[:240]))
    return out


def _json_walk(obj, path, nums, rows):
    """Every number of a JSON value with its key path and the strings of its object as context; an object that
    holds a position (three numbers) and lengths in its strings is a row (z, the lengths) of the two-lines
    estimator."""
    if isinstance(obj, dict):
        strings = " ".join(str(v) for v in obj.values() if isinstance(v, str))
        vals = []
        for k, v in obj.items():
            kp = "%s.%s" % (path, k) if path else str(k)
            if isinstance(v, str):
                for val, raw, clause in _text_lengths(v, kp + ": "):
                    nums.append({"v": val, "raw": raw, "line": 0, "ctx": clause})
                    vals.append(val)
            elif _is_num(v):
                nums.append({"v": float(v) / 1000.0 if str(k).endswith("_mm") else float(v), "raw": repr(v),
                             "line": 0, "ctx": ("%s %s" % (kp, strings))[:240]})
        for k, v in obj.items():
            kp = "%s.%s" % (path, k) if path else str(k)
            if isinstance(v, list) and len(v) == 3 and all(_is_num(x) for x in v):
                inside = [float(x) for x in v]
                rows.append((inside[2], [x for x in vals if 0.05 <= x <= 0.5 and x not in inside], 0,
                             ("%s %s" % (kp, strings))[:240]))
                for i, x in enumerate(v):
                    nums.append({"v": float(x), "raw": repr(x), "line": 0, "ctx": ("%s[%d] %s" % (kp, i, strings))[:240]})
            elif isinstance(v, (dict, list)):
                _json_walk(v, kp, nums, rows)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            kp = "%s[%d]" % (path, i)
            if _is_num(v):
                nums.append({"v": float(v), "raw": repr(v), "line": 0, "ctx": kp})
            elif isinstance(v, str):
                for val, raw, clause in _text_lengths(v, kp + ": "):
                    nums.append({"v": val, "raw": raw, "line": 0, "ctx": clause})
            else:
                _json_walk(v, kp, nums, rows)


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def numbers(path):
    """([{"v" (m), "raw", "line", "ctx"}], [(z, [other lengths], line, ctx)]) of one file: the lengths of every line
    that carries a length unit or a position in S, every number of a table row of a document that states its unit
    once or whose column header names it (text), every number with its key path and its object's strings (JSON)."""
    with open(path, "rb") as fh:
        text = fh.read(8 << 20).decode("utf-8", "replace")
    nums, rows = [], []
    if path.endswith(".json"):
        try:
            obj = json.loads(text)
        except ValueError:
            obj = None
        if obj is not None:
            _json_walk(obj, "", nums, rows)
            return nums, rows
    doc_unit = "m" if _UNIT_STATED.search(text) else None
    header = None
    for i, line in enumerate(text.splitlines(), 1):
        st = line.strip()
        if st.startswith("|"):
            cells = _cells(st)
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            if header is None:
                header = cells
                continue
            vals = []
            for j, c in enumerate(cells):
                head = header[j] if j < len(header) else ""
                hu = _HEAD_UNIT.search(head)
                unit = (hu.group(1).lower() if hu else doc_unit)
                if unit not in ("m", "mm", "cm"):
                    unit = None
                for val, raw, clause in _text_lengths(c, "", unit):
                    nums.append({"v": val, "raw": raw, "line": i, "ctx": ("%s | %s%s" % (
                        cells[0], (head + ": ") if head else "", clause))[:240] if j else clause[:240]})
                    vals.append(val)
            for m in _TRIPLE.finditer(st):
                z = float(m.group(3))
                inside = [float(m.group(k)) for k in (1, 2, 3)]
                rows.append((z, [v for v in vals if 0.05 <= v <= 0.5 and v not in inside], i, st[:240]))
            continue
        header = None
        if not _UNIT_LINE.search(line) and not doc_unit:
            continue
        vals = []
        for clause in _CLAUSE.split(line):
            if not _UNIT_LINE.search(clause) and not _TRIPLE.search(line) and not doc_unit:
                continue
            for val, raw, ctx in _text_lengths(clause, "", doc_unit):
                nums.append({"v": val, "raw": raw, "line": i, "ctx": ctx})
                vals.append(val)
        for m in _TRIPLE.finditer(line):
            ctx = line.strip()[:240]
            z = float(m.group(3))
            inside = [float(m.group(k)) for k in (1, 2, 3)]
            others = [v for v in vals if 0.05 <= v <= 0.5 and v not in inside]
            rows.append((z, others, i, ctx))
    return nums, rows


def _says(ctx, pattern):
    return re.search(pattern, ctx.lower()) is not None


def _qwords(k):
    return WORDS["leg"] if k.startswith("leg_") else WORDS[k]


# ------------------------------------------------------------------------------------------------ the audit by value
# every number as written: a sign (also the typographic minus), digits with an optional fraction, an optional
# exponent; not a part of a word or of a dotted version; a group of thousands ("1,150") is read joined as well
_VNUM = re.compile(r"(?<![\w.])([-+\u2212]?)(\d+(?:\.\d*)?|\.\d+)(?:[eE]([-+]?\d+))?(?!\d)")
_GROUPED = re.compile(r"(?<![\w.,])([-+\u2212]?)(\d{1,3}(?:,\d{3})+)(\.\d+)?(?![\d,])")
_CM_AFTER = re.compile(r"\s*cm\b")
READINGS = ("m", "mm")


def _readings(v, cm=False):
    """[(reading, value in m)] of one number: as metres and as millimetres (and as centimetres when "cm" follows)."""
    out = [("m", v), ("mm", v / 1000.0)]
    if cm:
        out.append(("cm", v / 100.0))
    return out


def _text_values(text):
    """[(value, raw, followed by cm)] of every number of a text."""
    out = []
    for m in _VNUM.finditer(text):
        sign = -1.0 if m.group(1) in ("-", "\u2212") else 1.0
        body = m.group(2) + ("e" + m.group(3) if m.group(3) else "")
        try:
            v = sign * float(body)
        except ValueError:
            continue
        out.append((v, m.group(0), bool(_CM_AFTER.match(text, m.end()))))
    for m in _GROUPED.finditer(text):
        sign = -1.0 if m.group(1) in ("-", "\u2212") else 1.0
        v = sign * float(m.group(2).replace(",", "") + (m.group(3) or ""))
        out.append((v, m.group(0), bool(_CM_AFTER.match(text, m.end()))))
    return out


def _json_values(obj, path, out):
    """Every number of a JSON value (and every number written in its strings) with its key path as context."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            _json_values(v, "%s.%s" % (path, k) if path else str(k), out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _json_values(v, "%s[%d]" % (path, i), out)
    elif _is_num(obj):
        out.append((float(obj), repr(obj), False, 0, path))
    elif isinstance(obj, str):
        for v, raw, cm in _text_values(obj):
            out.append((v, raw, cm, 0, ("%s: %s" % (path, obj))[:240]))


def all_values(path):
    """[(value, raw, followed by cm, line, context)] of every number of one file: a JSON file by its values (key path
    as context; a file that does not parse is read as text), any other file line by line."""
    with open(path, "rb") as fh:
        text = fh.read(8 << 20).decode("utf-8", "replace")
    out = []
    if path.endswith(".json"):
        try:
            obj = json.loads(text)
        except ValueError:
            obj = None
        if obj is not None:
            _json_values(obj, "", out)
            return out
    for i, line in enumerate(text.splitlines(), 1):
        for v, raw, cm in _text_values(line):
            out.append((v, raw, cm, i, line.strip()[:240]))
    return out


def _num(x):
    return float(str(x).replace("\u2212", "-").replace(",", ""))


ALLOW_FORMAT = "mstwin-audit-allow/2"
_GLOB = re.compile(r"[*?\[]")


def load_allow(path):
    """The reviewed list (``mstwin-audit-allow/2``): {"format", "entries": [{"document" (a document's name as the
    audit names it, or a list of names; no pattern), "place" ({"line": a regular expression the number's line must
    match} for a text document, or {"key": the number's JSON key path, ``*`` matching any run of characters}),
    "number" (as written, compared by value; a list of them; or {"from", "to"}), "read_as" (m | mm | cm, or a list),
    "quantity" (a graded quantity, or a list), "reason", optionally "finding": "value" (a number read by value, the
    default) or "estimate" (an estimate of the documents' words, ``number`` its value)}]}. A number is admitted only
    at its place in a named document: an entry without a document, a place, a number, a reading, a quantity or a
    reason, a document named by a pattern, or a list of an older format is a usage error."""
    if not path:
        return []
    with open(path) as fh:
        d = json.load(fh)
    if d.get("format") != ALLOW_FORMAT:
        raise ValueError("%s: not an %s list (a number is admitted only at a place)" % (path, ALLOW_FORMAT))
    out = []
    for i, e in enumerate(d.get("entries") or []):
        for k in ("document", "place", "number", "read_as", "quantity", "reason"):
            if e.get(k) in (None, "", [], {}) or (k == "reason" and not str(e[k]).strip()):
                raise ValueError("%s: entry %d has no %s" % (path, i, k))
        place = e["place"]
        if not isinstance(place, dict) or len(place) != 1 or not set(place) <= {"line", "key"} or \
                not str(next(iter(place.values()))).strip():
            raise ValueError("%s: entry %d: the place is {\"line\": <pattern>} or {\"key\": <key path>}" % (path, i))
        if "line" in place:
            re.compile(place["line"])
        reads = e["read_as"] if isinstance(e["read_as"], list) else [e["read_as"]]
        if not all(r in READINGS + ("cm",) for r in reads):
            raise ValueError("%s: entry %d: read_as is m, mm or cm" % (path, i))
        n = e["number"]
        if isinstance(n, dict):
            rng = (_num(n["from"]), _num(n["to"]))
            if not rng[0] <= rng[1]:
                raise ValueError("%s: entry %d: an empty range" % (path, i))
            vals = None
        else:
            rng, vals = None, [_num(x) for x in (n if isinstance(n, list) else [n])]
        qs = e["quantity"] if isinstance(e["quantity"], list) else [e["quantity"]]
        docs = e["document"] if isinstance(e["document"], list) else [e["document"]]
        if any(_GLOB.search(str(x)) for x in docs):
            raise ValueError("%s: entry %d: a document is named, never matched by a pattern" % (path, i))
        finding = e.get("finding", "value")
        if finding not in ("value", "estimate"):
            raise ValueError("%s: entry %d: finding is value or estimate" % (path, i))
        out.append({"document": docs[0] if len(docs) == 1 else docs, "documents": [str(x) for x in docs],
                    "values": vals, "range": rng, "read_as": reads, "quantities": qs, "place": dict(place),
                    "finding": finding, "reason": e["reason"], "index": i})
    return out


def _at_place(place, hit):
    """Does the hit stand at the entry's place: its line (a text document) or its key path (a JSON document; ``*`` in
    the place matches any run of characters, every other character itself)?"""
    if "line" in place:
        return bool(hit.get("line")) and re.search(place["line"], hit["context"]) is not None
    if hit.get("line"):
        return False
    key = hit["context"].split(": ", 1)[0]
    pat = "^" + ".*".join(re.escape(part) for part in str(place["key"]).split("*")) + "$"
    return re.match(pat, key) is not None


def _allowed_by(hit, allow, finding="value"):
    for i, e in enumerate(allow):
        if e["finding"] != finding or hit["document"] not in e["documents"]:
            continue
        if hit["reading"] not in e["read_as"] or hit["quantity"] not in e["quantities"]:
            continue
        v = hit["value"]
        if e["range"] is not None:
            if not e["range"][0] <= v <= e["range"][1]:
                continue
        elif not any(abs(v - x) <= 1e-9 * max(1.0, abs(x)) for x in e["values"]):
            continue
        if not _at_place(e["place"], hit):
            continue
        return i
    return None


PLACES_FORMAT = "mstwin-audit-places/1"


def load_places(path):
    """The reviewed places (``mstwin-audit-places/1``): {"places": [{"document" (a name), "place" ({"line": a regular
    expression} or {"key": a key path, ``*`` any run of characters}), "reason", optionally "quantities": the
    quantities admitted there (default: any)}]}: where a number of a named document may lie within a zero band
    for the reason given. A place without a document, a place or a reason is a usage error."""
    with open(path) as fh:
        d = json.load(fh)
    if d.get("format") != PLACES_FORMAT:
        raise ValueError("%s: not an %s table" % (path, PLACES_FORMAT))
    out = []
    for i, e in enumerate(d.get("places") or []):
        for k in ("document", "place", "reason"):
            if not e.get(k) or (k == "reason" and not str(e[k]).strip()):
                raise ValueError("%s: place %d has no %s" % (path, i, k))
        pl = e["place"]
        if not isinstance(pl, dict) or len(pl) != 1 or not set(pl) <= {"line", "key"}:
            raise ValueError("%s: place %d: {\"line\": <pattern>} or {\"key\": <key path>}" % (path, i))
        if "line" in pl:
            re.compile(pl["line"])
        if _GLOB.search(str(e["document"])):
            raise ValueError("%s: place %d: a document is named, never matched by a pattern" % (path, i))
        out.append({"document": str(e["document"]), "place": dict(pl), "reason": str(e["reason"]),
                    "quantities": list(e.get("quantities") or []), "index": i})
    return out


def allow_from_places(res, places):
    """A reviewed list (``mstwin-audit-allow/2``) of one audited set of documents from an audit of it without a list
    (``res``) and the
    reviewed places: every hit by value and every estimate within a zero band that stands at a reviewed place of its
    document is admitted there (one entry per document, place, reading and quantity, with its numbers); what stands
    at no reviewed place stays out (a hit)."""
    groups = {}

    def place_of(f):
        for pl in places:
            if pl["document"] == f["document"] and _at_place(pl["place"], f) and \
                    (not pl["quantities"] or f["quantity"] in pl["quantities"]):
                return pl
        return None

    for h in res["by_value"]["hits"]:
        pl = place_of(h)
        if pl is not None:
            g = groups.setdefault(("value", pl["index"], h["reading"], h["quantity"]), {"pl": pl, "values": set()})
            g["values"].add(h["value"])
    for k, q in res["quantities"].items():
        for doc, sec in res["documents"].items():
            for e in sec["estimates"]:
                if e["quantity"] != k or not e["within_zero_band"]:
                    continue
                f = {"document": doc, "line": 1, "context": e["context"], "quantity": k}
                pl = place_of(f)
                if pl is not None:
                    g = groups.setdefault(("estimate", pl["index"], "m", k), {"pl": pl, "values": set()})
                    g["values"].add(e["estimate"])
    entries = []
    for (finding, _i, reading, quantity), g in sorted(groups.items(), key=lambda x: (x[0][1], x[0][0], x[0][2],
                                                                                      x[0][3])):
        e = {"document": g["pl"]["document"], "place": g["pl"]["place"], "number": sorted(g["values"]),
             "read_as": reading, "quantity": quantity, "reason": g["pl"]["reason"]}
        if finding == "estimate":
            e["finding"] = "estimate"
        entries.append(e)
    return {"format": ALLOW_FORMAT, "note": "made from this tool's audit and the reviewed places; it holds "
                                            "truths' neighbours: a review record, never given", "entries": entries}


def by_value(Q, per_doc_values, allow=()):
    """Every number of every document that lies within a graded quantity's zero band, read as metres and as
    millimetres (and as centimetres where "cm" follows), whatever words stand around it: {"hits": [not allowed],
    "allowed": [{"entry", "hits"}], "unused_allow": [entries that admitted nothing], "numbers": n}."""
    hits, allowed, n = [], {}, 0
    qs = sorted(Q.items())
    for doc, vals in per_doc_values:
        for v, raw, cm, line, ctx, fname in vals:
            n += 1
            for reading, x in _readings(v, cm):
                for k, q in qs:
                    err = abs(x - q["truth"])
                    if err < q["zero_band"]:
                        h = {"document": doc, "file": fname, "line": line, "raw": raw, "value": v, "reading": reading,
                             "as_m": round(x, 9), "quantity": k, "item": q["item"], "error_m": round(err, 6),
                             "zero_band_m": q["zero_band"], "context": ctx}
                        i = _allowed_by(h, allow)
                        if i is None:
                            hits.append(h)
                        else:
                            allowed.setdefault(i, []).append(h)
    return {"numbers": n, "hits": hits,
            "allowed": [{"entry": allow[i]["index"], "document": allow[i]["document"], "hits": len(allowed[i]),
                         "reason": allow[i]["reason"]} for i in sorted(allowed)],
            "unused_allow": [{"entry": e["index"], "document": e["document"], "reason": e["reason"]}
                             for i, e in enumerate(allow) if i not in allowed]}


def hit_line(h):
    """One printed line of a hit (the document, its line, the number as written, how it was read, the quantity)."""
    return "HIT %s%s: %s read as %s lies within the zero band of %s | %s" % (
        h["document"], (":%d" % h["line"]) if h["line"] else "", h["raw"], h["reading"], h["quantity"],
        " ".join(h["context"].split())[:160])


# ------------------------------------------------------------------------------------------------ the audit
def audit(tr, docs, allow=(), envelope=False):
    """{"documents": {doc: section}, "quantities": {q: its estimates and the best}, "by_value": every number within
    a zero band (see by_value; ``allow`` a reviewed list of load_allow)} (see the module's text). ``envelope``: the
    zero bands of every admissible installation (``quantities(tr, envelope=True)``: what the reviewed places are made
    from, so that they hold under any secret)."""
    Q = quantities(tr, envelope)
    sections, per_doc, per_doc_values = {}, [], []
    for d in docs:
        sec = {"owner": d["owner"], "source": d["source"], "status": d["status"], "why": d["why"],
               "files": [os.path.basename(f) for f in d["files"]], "lengths": 0, "numbers": 0, "estimates": []}
        nums, rows, vals = [], [], []
        for f in d["files"]:
            n_, r_ = numbers(f)
            nums += [dict(x, file=os.path.basename(f)) for x in n_]
            rows += [x + (os.path.basename(f),) for x in r_]
            base = d.get("path")
            rel = os.path.relpath(f, base) if base and os.path.isdir(base) else os.path.basename(f)
            vals += [x + (rel,) for x in all_values(f)]
        sec["lengths"] = len(nums)
        sec["numbers"] = len(vals)
        sections[d["doc"]] = sec
        per_doc.append((d["doc"], nums, rows))
        per_doc_values.append((d["doc"], vals))
    est = {k: [] for k in Q}
    admitted_est = {}

    def put(doc, k, v, how, ctx, kind, line=1):
        q = Q[k]
        e = {"quantity": k, "item": q["item"], "estimate": round(float(v), 6), "truth": q["truth"],
             "error_m": round(abs(float(v) - q["truth"]), 6), "zero_band_m": q["zero_band"], "kind": kind,
             "how": how, "context": ctx[:240], "document": doc}
        e["within_zero_band"] = bool(e["error_m"] < q["zero_band"])
        if e["within_zero_band"]:
            probe = {"document": doc, "reading": "m", "quantity": k, "value": e["estimate"], "line": line or 1,
                     "context": e["context"]}
            i = _allowed_by(probe, allow, "estimate")
            if i is not None:
                e["admitted_by"] = allow[i]["index"]
                admitted_est.setdefault(i, 0)
                admitted_est[i] += 1
        est[k].append(e)
        sections[doc]["estimates"].append(e)

    centres, widths, aboves, outsides = [], [], [], []
    for doc, nums, rows in per_doc:
        for n in nums:
            for k in Q:
                if _says(n["ctx"], _qwords(k)):
                    put(doc, k, n["v"], "stated: %s" % n["raw"], n["ctx"], "stated")
            if _says(n["ctx"], CENTRE) and 0.0 < n["v"] < 2.0:
                centres.append((doc, n))
            if _says(n["ctx"], WIDTH) and 0.1 < n["v"] < 2.0:
                widths.append((doc, n))
            if _says(n["ctx"], ABOVE) and 0.0 < n["v"] < 0.5:
                aboves.append((doc, n))
            if _says(n["ctx"], OUTSIDE) and 0.0 < n["v"] < 0.2:
                outsides.append((doc, n))
        usable = [(z, hs[0], ln, ctx) for z, hs, ln, ctx, _f in rows if len(hs) == 1]
        for i, (z1, h1, l1, c1) in enumerate(usable):
            for z2, h2, l2, c2 in usable[i + 1:]:
                if abs(h2 - h1) < 1e-6:
                    continue
                f = (z2 - z1) / (h2 - h1)
                if 0.0 <= f <= 1.0:
                    put(doc, "belt_top_z", z1 - f * h1,
                        "two lines: z %g at h %g (line %d), z %g at h %g (line %d): z = b + %.3f h"
                        % (z1, h1, l1, z2, h2, l2, f), c1 + " | " + c2, "two_lines")
    edges = []
    for dc, c in centres:
        for dw, w in widths:
            for k, sg in (("belt_near_edge_x", -1), ("belt_far_edge_x", 1)):
                v = c["v"] + sg * w["v"] / 2
                put(dc, k, v, "centre line %s %s half the belt width %s (%s)" % (c["raw"], "+-"[sg < 0], w["raw"], dw),
                    c["ctx"], "chain")
                edges.append((k, v))
    for do, o in outsides:
        for k, edge_k, sg in (("far_rail_face_x", "belt_far_edge_x", 1), ("near_guide_face_x", "belt_near_edge_x", -1),
                              ("lip_face_x", "belt_near_edge_x", -1)):
            if _says(o["ctx"], _qwords(k)):
                for ek, v in edges:
                    if ek == edge_k:
                        put(do, k, v + sg * o["v"], "an edge estimate %.4f %s %s outside" % (v, "+-"[sg < 0], o["raw"]),
                            o["ctx"], "chain")
    qs = {}
    for k, q in Q.items():
        within = sorted((e for e in est[k] if e["within_zero_band"] and "admitted_by" not in e),
                        key=lambda e: e["error_m"])
        near = sorted(est[k], key=lambda e: e["error_m"])
        qs[k] = dict(q, estimates=len(est[k]), best=(near[0] if near else None), computable=bool(within),
                     computable_from=sorted({e["document"] for e in within}))
    for sec in sections.values():
        sec["estimates"].sort(key=lambda e: (not e["within_zero_band"], e["quantity"], e["error_m"]))
        sec["within_zero_band"] = sorted({e["quantity"] for e in sec["estimates"] if e["within_zero_band"]})
        sec["estimates"] = sec["estimates"][:60]
    bv = by_value(Q, per_doc_values, allow)
    used = {a_["entry"] for a_ in bv["allowed"]} | {allow[i]["index"] for i in admitted_est}
    bv["allowed_estimates"] = [{"entry": allow[i]["index"], "document": allow[i]["document"], "estimates": n_,
                                "reason": allow[i]["reason"]} for i, n_ in sorted(admitted_est.items())]
    bv["unused_allow"] = [x for x in bv["unused_allow"] if x["entry"] not in used]
    for h in bv["hits"]:
        sections[h["document"]].setdefault("value_hits", 0)
        sections[h["document"]]["value_hits"] += 1
    return {"format": "mstwin-published-against-graded/3", "documents": sections, "quantities": qs,
            "by_value": bv, "value_hits": len(bv["hits"]),
            "computable": sorted(k for k, v in qs.items() if v["computable"]),
            "missing_documents": sorted(d["doc"] for d in docs if d["status"] in UNREAD),
            "assets_not_read": sorted(d["doc"] for d in docs if d["status"] == "asset"),
            "rule": "an estimator is defined by the documents' words (stated lengths and the chains of the module's "
                    "text); computable: one of a quantity's estimates lies within the item's zero band of the truth; "
                    "by value: every number of every document read as metres and as millimetres (and centimetres "
                    "where cm follows) within a quantity's zero band is a hit unless the reviewed list admits it"}


# what a listed file may be without being read: geometry and pictures (never documents)
BINARY_EXT = (".stl", ".obj", ".ply", ".glb", ".gltf", ".msh", ".png", ".jpg", ".jpeg", ".npz", ".npy", ".ktx",
              ".step", ".stp", ".bin", ".hdr", ".exr")
UNREAD = ("missing", "not_generated", "asset", "unreadable")


def unread_status(d):
    """The document's status, a listed file that is neither text nor geometry or a picture named ``unreadable``."""
    if d["status"] == "no_text" and d.get("path") and os.path.isfile(d["path"]) and \
            not d["path"].lower().endswith(BINARY_EXT):
        return "unreadable"
    return d["status"]


def exit_status(res, allow_missing=False):
    """3: a document the agent is given could not be read or generated, an asset line has no folder, or a required
    input of the audit is missing (it is not whole; unless ``allow_missing``); else 1: a number of a document
    lies within a graded quantity's zero band beyond the reviewed list's places, or a graded quantity is computable
    from the documents; else 0."""
    if res["missing_documents"] and not allow_missing:
        return 3
    if res["computable"] or res.get("value_hits"):
        return 1
    return 0


def delivering_stages(pkg_root=None):
    """The stage keys the packages' manifests deliver files to (``deliver <src> <stage-key>/<path>`` lines)."""
    root = pkg_root or PKG_ROOT
    keys = set()
    for owner in sorted(os.listdir(root)):
        p = os.path.join(root, owner, "AGENT_FILES.txt")
        if not os.path.isfile(p):
            continue
        with open(p) as fh:
            for kind, _src, dest in manifest_items(owner, fh.read()):
                if kind == "file" and dest.startswith("works/"):
                    keys.add(dest.split("/")[1])
    return sorted(keys)


def _asset_arg(text):
    name, sep, folder = text.partition("=")
    if not sep or not name or not folder:
        raise ValueError("--asset takes <name>=<folder>")
    return name.strip("/"), folder


def main(argv=None):
    """The tool's command (see the module's text; a tool of review, not a step of the task's build): exit 0 clean,
    1 on a hit, 3 on a document that could not be read or generated or a required input that is missing (3 before
    1), 2 on a usage error. One printed line per hit and per missing document, then one summary line."""
    import argparse
    import tempfile
    ap = argparse.ArgumentParser(prog="mstwin.docaudit")
    ap.add_argument("hidden")
    ap.add_argument("out")
    ap.add_argument("--given", default=None, help="the folder generated documents are written to (a temporary "
                                                  "folder when not given)")
    ap.add_argument("--pack", default=None)
    ap.add_argument("--works-config", default=None)
    ap.add_argument("--instruction", default=None)
    ap.add_argument("--extra", nargs="*", default=[])
    ap.add_argument("--delivered", nargs="*", default=[])
    ap.add_argument("--asset", action="append", default=[])
    ap.add_argument("--allow", default=None)
    ap.add_argument("--allow-missing", action="store_true")
    ap.add_argument("--make-allow", default=None, metavar="PLACES",
                    help="make a reviewed list from the reviewed places and this audit, write it to "
                         "--allow-out and judge with it")
    ap.add_argument("--allow-out", default=None)
    ap.add_argument("--only", action="store_true",
                    help="read the --extra documents alone (no manifest is read, no input is required)")
    ap.add_argument("--envelope", action="store_true",
                    help="judge against the zero bands of every installation the hidden folder's draw admits (the "
                         "review of the places)")
    try:
        a = ap.parse_args(argv)
        assets = dict(_asset_arg(x) for x in a.asset)
        if a.make_allow and (a.allow or not a.allow_out):
            raise ValueError("--make-allow takes --allow-out and no --allow")
        allow = load_allow(a.allow)
        places = load_places(a.make_allow) if a.make_allow else None
    except (ValueError, OSError) as exc:
        print("usage error: %s" % exc, file=sys.stderr)
        return 2
    except SystemExit as exc:
        return 2 if exc.code else 0
    from .truth import load_truth
    tr = load_truth(a.hidden)
    tmpdir = None
    given = a.given
    if not given:
        tmpdir = tempfile.mkdtemp(prefix="mstwin_audit_")
        given = tmpdir
    try:
        docs = extra_docs(a.extra) if a.only else collect(given, a.pack, a.extra, works_config=a.works_config,
                                                           assets=assets)
        if a.only:
            pass
        elif a.instruction:
            docs.append(instruction_doc(a.instruction))
        else:
            docs.append({"doc": "instruction.md", "owner": "instruction", "source": None, "status": "missing",
                         "why": "a required input of the audit: --instruction", "files": []})
        got = [] if a.only else delivered(a.delivered)
        docs += got
        if a.only:
            pass
        elif not a.delivered:
            docs.append({"doc": "works/", "owner": "delivered", "source": None, "status": "missing",
                         "why": "a required input of the audit: --delivered <one whole session folder>", "files": []})
        else:
            have = {d["doc"].split("/")[1] for d in got if d["doc"].startswith("works/")}
            for key in delivering_stages():
                if key not in have:
                    docs.append({"doc": "works/%s/" % key, "owner": "delivered", "source": " ".join(a.delivered),
                                 "status": "missing", "why": "the session folder holds no delivery of the stage "
                                                             "(one whole session folder is required)", "files": []})
        for d in docs:
            d["status"] = unread_status(d)
        if places is not None:
            made = allow_from_places(audit(tr, docs, [], a.envelope), places)
            tmp = a.allow_out + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(made, fh, indent=1)
            os.replace(tmp, a.allow_out)
            allow = load_allow(a.allow_out)
        res = audit(tr, docs, allow, a.envelope)
    finally:
        if tmpdir:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)
    tmp = a.out + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(res, fh, indent=1)
    os.replace(tmp, a.out)
    for h in res["by_value"]["hits"]:
        print(hit_line(h))
    for k in res["computable"]:
        print("HIT computable %s from %s" % (k, ", ".join(res["quantities"][k]["computable_from"])))
    for d in docs:
        if d["status"] in UNREAD:
            print("MISSING %s (%s): %s" % (d["doc"], d["status"], d["why"] or d["source"]))
    for e in res["by_value"]["unused_allow"]:
        print("UNUSED allow entry %d (%s): %s" % (e["entry"], e["document"], e["reason"][:100]))
    rc = exit_status(res, a.allow_missing)
    print("mstwin.docaudit: %d documents, %d numbers, %d hits, %d admitted by the reviewed list, %d computable, "
          "%d missing: exit %d" % (len(res["documents"]), res["by_value"]["numbers"], res["value_hits"],
                                   sum(x["hits"] for x in res["by_value"]["allowed"]), len(res["computable"]),
                                   len(res["missing_documents"]), rc))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
