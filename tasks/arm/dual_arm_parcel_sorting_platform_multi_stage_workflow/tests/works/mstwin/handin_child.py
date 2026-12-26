"""The twin hand-in's parser and measuring child: checks a hand-in folder against the twin contract
(``contract.json`` beside this file), compiles its MJCF, writes a plain description of what the gate reads (numbers
only) and, when it is given an attempt's probes on standard input, measures the twin with the gate's own instruments
(``standard.py`` beside this file). It holds no station data.

    python -I -B handin_child.py <hand-in folder> <out folder>             the format check (stdin is never read)
    python -I -B handin_child.py <hand-in folder> <out folder> --probes    the gate's run: probes on stdin
    ... --limit-scale=<k>                                                  the compile's CPU limit times k (a
                                                                           re-computation under wider limits)

Exit status 0 when the run reached its end (a description or a contract finding), LIMIT_EXIT (3) after it wrote a
result that names a limit it met or ``measure`` (so that the works run it once more), 0 for ``internal``.

Writes ``<out>/desc.json``: {"format": "mstwin-desc/1", "ok": true, "geoms": [...], "belt": {...}, "sites": {...},
"cameras": {...}, "site": {...}, "stats": {...}, "readings": {...}} or {"ok": false, "error": <code>, "detail":
<text>}. Codes: the contract's own (``files``, ``xml``, ``element``, ``numbers``, ``compile``, ``caps``, ``names``,
``site_json``: the hand-in breaks the contract; an exception the check meets while it reads the hand-in's files
is the finding of the phase it was met in, under that phase's code, naming the phase and the exception's type);
``limit`` (the run met one of the contract's limits: the address
space, the output size, the compile's CPU seconds; ``limit`` names it); ``measure`` (the instruments failed on this
hand-in); ``internal`` (the probes it was given could not be read). Without probes the instruments are exercised on
probes made from the hand-in's own geometry, so that the format check meets what the gate's run would meet. Every
pose is in the world frame of the compiled model (S) at the model's reference configuration. Standard library,
numpy and mujoco only.
"""

import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FORMAT = "mstwin-desc/1"
CONTRACT_CODES = ("files", "xml", "element", "numbers", "compile", "caps", "names", "site_json")
MAX_PROBES_BYTES = 8 << 20
READING_MAX_M = 1000.0
LIMIT_EXIT = 3
LIMIT_SCALE = [1.0]
_NUMERIC = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


class Refused(Exception):
    def __init__(self, code, detail=""):
        Exception.__init__(self, code)
        self.code, self.detail = code, str(detail)[:600]


class LimitMet(Exception):
    def __init__(self, limit, detail=""):
        Exception.__init__(self, limit)
        self.limit, self.detail = limit, str(detail)[:300]


def _contract():
    with open(os.path.join(HERE, "contract.json")) as fh:
        return json.load(fh)


def _safe_rel(p):
    if not isinstance(p, str) or not p or p.startswith("/") or "\\" in p or "\x00" in p:
        return False
    parts = [q for q in p.split("/") if q not in ("", ".")]
    return bool(parts) and ".." not in parts


def check_files(root, C):
    F = C["files"]
    n, total = 0, 0
    for dp, dns, fns in os.walk(root, followlinks=False):
        for d in dns:
            if os.path.islink(os.path.join(dp, d)):
                raise Refused("files", "a link in the hand-in")
        for f in fns:
            p = os.path.join(dp, f)
            if os.path.islink(p) or not os.path.isfile(p):
                raise Refused("files", "not a regular file: %s" % os.path.relpath(p, root))
            n += 1
            total += os.path.getsize(p)
            rel = os.path.relpath(p, root)
            if rel not in F["required"] and os.path.splitext(f)[1].lower() not in F["asset_extensions"]:
                raise Refused("files", "a file of a kind the contract does not take: %s" % rel)
    if n > F["max_files"] or total > F["max_total_bytes"]:
        raise Refused("files", "more than %d files or %d bytes" % (F["max_files"], F["max_total_bytes"]))
    for r in F["required"]:
        if not os.path.isfile(os.path.join(root, r)):
            raise Refused("files", "missing %s" % r)
    if os.path.getsize(os.path.join(root, "station.xml")) > F["max_xml_bytes"]:
        raise Refused("files", "station.xml is larger than %d bytes" % F["max_xml_bytes"])
    if os.path.getsize(os.path.join(root, "site.json")) > F["max_site_json_bytes"]:
        raise Refused("files", "site.json is larger than %d bytes" % F["max_site_json_bytes"])


def check_tokens(tag, attr, value, C):
    """Every number in an attribute: plain decimal, at most the contract's characters, finite; no word for a
    non-finite number and no hexadecimal number in any attribute."""
    N = C["numbers"]
    for t in str(value).split():
        tl = t.lower().lstrip("+-")
        if tl in N["refused_words"] or re.match(r"^(%s)([^a-z0-9_]|$)" % "|".join(N["refused_words"]), tl):
            raise Refused("numbers", "<%s %s=...>: %r is not a finite number" % (tag, attr, t[:40]))
        if N.get("hex_refused") and re.match(r"^[+-]?0[xX]", t):
            raise Refused("numbers", "<%s %s=...>: hexadecimal numbers are not taken" % (tag, attr))
        if _NUMERIC.match(t):
            if len(t) > N["max_chars"]:
                raise Refused("numbers", "<%s %s=...>: a number of more than %d characters" % (tag, attr,
                                                                                            N["max_chars"]))
            if not math.isfinite(float(t)):
                raise Refused("numbers", "<%s %s=...>: %r overflows" % (tag, attr, t[:40]))


def check_size(attrib, C):
    """<size>: the model's memory (``memory``, bytes with an optional K, M, G or T) at most the contract's arena
    cap; the counts that size the model's buffers at most the contract's cap for them."""
    caps = C["caps"]
    v = attrib.get("memory")
    if v is not None and v.strip() != "-1":
        mm = re.match(r"^(\d+(\.\d+)?)([KMGT]?)$", v.strip(), re.I)
        if not mm:
            raise Refused("numbers", "<size memory=%r>: bytes with an optional K, M, G or T" % v[:40])
        n = float(mm.group(1))
        if mm.group(3):
            n *= 1024 ** ("KMGT".find(mm.group(3).upper()) + 1)
        if n > float(caps["model_arena_bytes"]):
            raise Refused("caps", "<size memory=...> is larger than the contract's cap of %d bytes"
                          % caps["model_arena_bytes"])
    for a, val in attrib.items():
        if a == "memory":
            continue
        try:
            k = int(float(val))
        except ValueError:
            raise Refused("numbers", "<size %s=...> is a number" % a)
        if k > int(caps["size_counts"]):
            raise Refused("caps", "<size %s=...> is larger than %d" % (a, caps["size_counts"]))


def check_xml(root, C):
    import xml.etree.ElementTree as ET
    raw = open(os.path.join(root, "station.xml"), "rb").read()
    low = raw.lower()
    if b"<!doctype" in low or b"<!entity" in low or b"<?xml-stylesheet" in low:
        raise Refused("xml", "document type declarations and entities are not taken")
    E = C["elements"]
    # nesting depth and element count, read before the tree is built
    depth, count = 0, 0
    try:
        for ev, _el in ET.iterparse(__import__("io").BytesIO(raw), events=("start", "end")):
            if ev == "start":
                depth += 1
                count += 1
                if depth > E["max_depth"]:
                    raise Refused("xml", "elements nested deeper than %d" % E["max_depth"])
                if count > E["max_elements"]:
                    raise Refused("xml", "more than %d elements" % E["max_elements"])
            else:
                depth -= 1
    except ET.ParseError as exc:
        raise Refused("xml", "station.xml does not parse: %s" % exc)
    try:
        tree = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise Refused("xml", "station.xml does not parse: %s" % exc)
    allowed = set(E["allowed"])
    forbidden = {k: set(v) for k, v in E["forbidden_attributes"].items()}
    files = {k: set(v) for k, v in E["file_attributes"].items()}
    dirs = {k: set(v) for k, v in E["dir_attributes"].items()}
    if tree.tag != "mujoco":
        raise Refused("xml", "the root element is not <mujoco>")
    n_act = 0
    for el in tree.iter():
        tag = el.tag
        if not isinstance(tag, str) or tag not in allowed:
            raise Refused("element", "<%s> is not on the contract's element list" % tag)
        for a, v in el.attrib.items():
            if a in forbidden.get(tag, ()):
                raise Refused("element", "<%s %s=...> is not taken" % (tag, a))
            if a in files.get(tag, ()) or a in dirs.get(tag, ()):
                if not _safe_rel(v):
                    raise Refused("element", "<%s %s=%r>: a plain relative path inside the hand-in" % (tag, a, v))
                continue
            check_tokens(tag, a, v, C)
        if tag == "size":
            check_size(el.attrib, C)
        if tag == "camera" and el.attrib.get("mode", "fixed") not in E["camera_mode_allowed"]:
            raise Refused("element", "cameras are fixed")
        if tag in ("velocity", "general"):
            n_act += 1
            if el.attrib.get("joint") != C["names"]["belt_joint"]:
                raise Refused("element", "the only actuator drives %s" % C["names"]["belt_joint"])
            for a in ("tendon", "site", "body", "jointinparent", "refsite", "slidersite", "cranksite"):
                if a in el.attrib:
                    raise Refused("element", "the belt's actuator acts on its joint only")
    if n_act > C["caps"]["actuators"]:
        raise Refused("element", "at most one actuator (the belt's)")
    return tree


def _mat(R):
    return [float(x) for x in R]


def _name(m, obj, i):
    import mujoco
    return mujoco.mj_id2name(m, obj, i) or ""


def _collides(m, g):
    return bool(int(m.geom_contype[g]) or int(m.geom_conaffinity[g]))


def _finite_model(m):
    """The first float array of the compiled model that holds a non-finite number (None: none does)."""
    import numpy as np
    for a in sorted(dir(m)):
        if a.startswith("_"):
            continue
        try:
            v = getattr(m, a)
        except Exception:  # noqa: BLE001 - an attribute the binding cannot give is not a number
            continue
        if isinstance(v, np.ndarray) and v.dtype.kind == "f" and v.size and not np.isfinite(v).all():
            return a
    for a in ("timestep", "gravity", "wind", "magnetic", "density", "viscosity", "impratio", "tolerance",
              "o_margin", "o_solref", "o_solimp", "o_friction"):
        v = np.asarray(getattr(m.opt, a, 0.0), float)
        if not np.isfinite(v).all():
            return "opt." + a
    return None


def _in_range(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi


def describe(root, C, xml_text=None):
    """The description of the hand-in's compiled model (``xml_text``: compile this text instead of the folder's
    station.xml; the works' own reference twin)."""
    import numpy as np
    import mujoco
    t0 = time.process_time()
    try:
        if xml_text is not None:
            spec = mujoco.MjSpec.from_string(xml_text)
        else:
            spec = mujoco.MjSpec.from_file(os.path.join(root, "station.xml"))
        # the works compile on one thread (the same model, and an address space that does not grow with the
        # host's number of cores)
        spec.compiler.usethread = False
        m = spec.compile()
    except MemoryError:
        raise
    except Exception as exc:  # noqa: BLE001 - the compiler's message goes back as the detail
        raise Refused("compile", str(exc).splitlines()[0] if str(exc) else type(exc).__name__)
    compile_s = time.process_time() - t0
    L = C["limits"]
    if compile_s > float(L["compile_cpu_s"]) * LIMIT_SCALE[0]:
        raise LimitMet("compile_cpu_s", "the compile took more than %g CPU seconds" % float(L["compile_cpu_s"]))
    caps, N = C["caps"], C["names"]
    if m.nbody > caps["bodies"] or m.ngeom > caps["geoms"] or m.nmesh > caps["meshes"]:
        raise Refused("caps", "too many bodies, geoms or meshes")
    if int(m.narena) > int(caps["model_arena_bytes"]) or int(m.nbuffer) > int(caps["model_buffer_bytes"]):
        raise Refused("caps", "the model's memory (its arena, or its buffer of model data) is larger than the "
                              "contract's cap")
    bad = _finite_model(m)
    if bad is not None:
        raise Refused("numbers", "the compiled model holds a number that is not finite (%s)" % bad)
    if m.njnt != 1:
        raise Refused("names", "the twin has exactly one joint: the belt's slide %s" % N["belt_joint"])
    if m.nu > caps["actuators"] or m.ntendon or m.neq or m.nsensor or m.nplugin or m.nflex or m.nskin or m.nmocap:
        raise Refused("names", "no actuator but the belt's, no tendon, equality, sensor, plugin, flex, skin or mocap")
    belt_b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, N["belt_body"])
    jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, N["belt_joint"])
    gid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, N["belt_geom"])
    fid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, N["floor_geom"])
    if belt_b < 0 or jid < 0 or gid < 0 or fid < 0:
        raise Refused("names", "the twin names its belt body, the belt's slide, the belt's surface geom and the floor")
    if int(m.jnt_type[jid]) != int(mujoco.mjtJoint.mjJNT_SLIDE) or int(m.jnt_bodyid[jid]) != belt_b:
        raise Refused("names", "%s is a slide joint of body %s" % (N["belt_joint"], N["belt_body"]))
    if int(m.body_parentid[belt_b]) != 0:
        raise Refused("names", "the belt body is a child of the world body")
    if int(m.geom_bodyid[gid]) != belt_b or int(m.geom_type[gid]) != int(mujoco.mjtGeom.mjGEOM_BOX):
        raise Refused("names", "the belt's surface is a box on the belt body")
    if not _collides(m, gid) or not _collides(m, fid):
        raise Refused("names", "the belt's surface and the floor are collision geoms (contype or conaffinity "
                               "not zero)")
    if m.nu == 1:
        aid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_ACTUATOR, N["belt_actuator"])
        if aid < 0 or int(m.actuator_trnid[aid][0]) != jid:
            raise Refused("names", "the actuator is %s on %s" % (N["belt_actuator"], N["belt_joint"]))
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    mujoco.mj_camlight(m, d)
    ext = float(caps["extent_m"])
    types = {int(getattr(mujoco.mjtGeom, "mjGEOM_" + t.upper())): t for t in C["collision_geom_types"]}
    geoms, meshes, mesh_index = [], [], {}
    vtot = 0
    for g in range(m.ngeom):
        if not _collides(m, g):
            continue
        t = int(m.geom_type[g])
        if t not in types:
            raise Refused("caps", "collision geom %d: type not taken (%s)" % (g, ", ".join(C["collision_geom_types"])))
        b = int(m.geom_bodyid[g])
        role = "belt" if g == gid else ("floor" if g == fid else "structure")
        if b == belt_b and g != gid:
            raise Refused("names", "the belt body carries one collision geom: %s" % N["belt_geom"])
        e = {"role": role, "name": _name(m, mujoco.mjtObj.mjOBJ_GEOM, g)[:80],
             "type": types[t], "size": [float(x) for x in m.geom_size[g]],
             "pos": [float(x) for x in d.geom_xpos[g]], "mat": _mat(d.geom_xmat[g]), "mesh": None,
             "body": "belt" if b == belt_b else "static"}
        if types[t] == "mesh":
            mid = int(m.geom_dataid[g])
            if mid not in mesh_index:
                a, n = int(m.mesh_vertadr[mid]), int(m.mesh_vertnum[mid])
                if n > caps["collision_mesh_vertices"]:
                    raise Refused("caps", "a collision mesh has more than %d vertices" % caps["collision_mesh_vertices"])
                vtot += n
                if vtot > caps["collision_mesh_vertices_total"]:
                    raise Refused("caps", "collision meshes hold more than %d vertices" %
                                  caps["collision_mesh_vertices_total"])
                verts = m.mesh_vert[a:a + n]
                if not np.isfinite(verts).all() or (n and float(np.abs(verts).max()) > ext):
                    raise Refused("caps", "a collision mesh's vertices are not finite or lie beyond %g m" % ext)
                mesh_index[mid] = len(meshes)
                meshes.append([[float(x) for x in v] for v in verts])
            e["mesh"] = mesh_index[mid]
        if role == "floor" and types[t] not in ("plane", "box"):
            raise Refused("names", "the floor is a plane or a box")
        for v in e["size"] + e["pos"] + e["mat"]:
            if not math.isfinite(v):
                raise Refused("numbers", "a geom has a number that is not finite")
        if max(abs(v) for v in e["pos"]) > ext:
            raise Refused("caps", "a collision geom lies more than %g m from the origin" % ext)
        if max(abs(v) for v in e["size"]) > ext:
            raise Refused("caps", "a collision geom is larger than %g m" % ext)
        geoms.append(e)
    if sum(1 for e in geoms if e["role"] == "structure") > caps["collision_geoms"]:
        raise Refused("caps", "more than %d collision geoms" % caps["collision_geoms"])
    ax = d.xmat[belt_b].reshape(3, 3) @ np.asarray(m.jnt_axis[jid], float)
    nax = float(np.linalg.norm(ax))
    if not math.isfinite(nax) or nax < 1e-9:
        raise Refused("names", "the belt's slide has no axis")
    belt = {"axis": [float(x) for x in ax / nax],
            "limited": bool(m.jnt_limited[jid]), "range": [float(x) for x in m.jnt_range[jid]]}
    sites = {}
    for s in N["sites"]:
        sid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, s)
        if sid < 0:
            raise Refused("names", "missing site %s" % s)
        if s in N["zone_sites"] and int(m.site_type[sid]) != int(mujoco.mjtGeom.mjGEOM_BOX):
            raise Refused("names", "site %s is a box spanning the zone" % s)
        if int(m.site_bodyid[sid]) == belt_b:
            raise Refused("names", "site %s is fixed to the station, not to the belt" % s)
        e = {"pos": [float(x) for x in d.site_xpos[sid]], "mat": _mat(d.site_xmat[sid]),
             "size": [float(x) for x in m.site_size[sid]], "type": int(m.site_type[sid])}
        if not all(_in_range(v, -ext, ext) for v in e["pos"] + e["size"] + e["mat"]):
            raise Refused("caps", "site %s lies or reaches more than %g m from the origin" % (s, ext))
        sites[s] = e
    cams = {}
    R = C["ranges"]
    flo, fhi = R["fovy_deg_open"]
    rlo, rhi = R["camera_resolution_px"]
    for c, (W, H) in N["cameras"].items():
        cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, c)
        if cid < 0:
            raise Refused("names", "missing camera %s" % c)
        if int(m.cam_bodyid[cid]) == belt_b or int(m.cam_mode[cid]) != 0:
            raise Refused("names", "camera %s is fixed to the station" % c)
        e = {"pos": [float(x) for x in d.cam_xpos[cid]], "mat": _mat(d.cam_xmat[cid]),
             "fovy_deg": float(m.cam_fovy[cid]), "resolution": [int(x) for x in m.cam_resolution[cid]]}
        if not all(_in_range(v, -ext, ext) for v in e["pos"] + e["mat"]):
            raise Refused("caps", "camera %s lies more than %g m from the origin" % (c, ext))
        if not (math.isfinite(e["fovy_deg"]) and flo < e["fovy_deg"] < fhi):
            raise Refused("numbers", "camera %s: fovy lies strictly between %g and %g degrees" % (c, flo, fhi))
        if not all(rlo <= v <= rhi for v in e["resolution"]):
            raise Refused("numbers", "camera %s: resolution between %d and %d pixels" % (c, rlo, rhi))
        cams[c] = e
    return {"geoms": geoms, "meshes": meshes, "belt": belt, "sites": sites, "cameras": cams,
            "stats": {"nbody": int(m.nbody), "ngeom": int(m.ngeom), "ncollision": len(geoms), "nmesh": int(m.nmesh),
                      "compile_cpu_s": round(compile_s, 3)}}


def _json_depth_ok(raw, max_depth):
    """The nesting depth of a JSON text (brackets outside strings) is at most ``max_depth``."""
    depth, in_str, esc = 0, False, False
    for ch in raw:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "[{":
            depth += 1
            if depth > max_depth:
                return False
        elif ch in "]}":
            depth -= 1
    return True


def strict_json(raw, max_depth, max_int_digits, max_chars):
    """A JSON text read strictly: nesting at most ``max_depth``, integers of at most ``max_int_digits`` digits,
    numbers of at most ``max_chars`` characters, every number finite, no duplicate keys. Raises ValueError."""
    if not _json_depth_ok(raw, max_depth):
        raise ValueError("nested deeper than %d" % max_depth)

    def pint(s):
        if len(s.lstrip("-")) > max_int_digits:
            raise ValueError("an integer of more than %d digits" % max_int_digits)
        return int(s)

    def pfloat(s):
        if len(s) > max_chars:
            raise ValueError("a number of more than %d characters" % max_chars)
        v = float(s)
        if not math.isfinite(v):
            raise ValueError("a number that overflows")
        return v

    def pconst(s):
        raise ValueError("%s is not a number the contract takes" % s)

    def pairs(kv):
        d = {}
        for k, v in kv:
            if k in d:
                raise ValueError("the key %r appears twice" % k[:40])
            d[k] = v
        return d

    try:
        return json.loads(raw, parse_int=pint, parse_float=pfloat, parse_constant=pconst, object_pairs_hook=pairs)
    except RecursionError:
        raise ValueError("nested too deeply")


def read_site(root, C, text=None):
    """site.json of the hand-in (``text``: read this text instead of the folder's file)."""
    S = C["site_json"]
    try:
        if text is None:
            text = open(os.path.join(root, "site.json"), "rb").read().decode("utf-8")
        s = strict_json(text, int(S["max_depth"]), int(S["max_int_digits"]), int(C["numbers"]["max_chars"]))
    except (ValueError, UnicodeDecodeError) as exc:
        raise Refused("site_json", "site.json is not JSON the contract takes: %s" % str(exc)[:200])
    Rg = S["ranges"]
    if not isinstance(s, dict) or s.get("format") != S["format"]:
        raise Refused("site_json", "site.json is format %s" % S["format"])
    tv = s.get("travel_direction")
    lo, hi = Rg["travel_direction"]
    if not (isinstance(tv, list) and len(tv) == 3 and all(_in_range(v, lo, hi) for v in tv)):
        raise Refused("site_json", "travel_direction is three numbers between %g and %g" % (lo, hi))
    cams = s.get("cameras")
    if not isinstance(cams, dict):
        raise Refused("site_json", "cameras is an object")
    out = {"travel_direction": [float(v) for v in tv], "cameras": {}}
    for c in C["names"]["cameras"]:
        e = cams.get(c)
        if not isinstance(e, dict):
            raise Refused("site_json", "cameras.%s is missing" % c)
        o = {}
        for k in S["camera_keys"]:
            v = e.get(k)
            lo, hi = Rg[k]
            if k == "T_S_cam":
                ok = isinstance(v, list) and len(v) == 4 and all(isinstance(r, list) and len(r) == 4 and all(
                    _in_range(x, lo, hi) for x in r) for r in v)
                if not ok:
                    raise Refused("site_json", "cameras.%s.T_S_cam is a 4 x 4 matrix of numbers between %g and %g"
                                  % (c, lo, hi))
                o[k] = [[float(x) for x in r] for r in v]
            elif k in ("width", "height"):
                if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                    raise Refused("site_json", "cameras.%s.%s is an integer between %d and %d" % (c, k, lo, hi))
                o[k] = int(v)
            else:
                if not _in_range(v, lo, hi):
                    raise Refused("site_json", "cameras.%s.%s is a number between %g and %g" % (c, k, lo, hi))
                o[k] = float(v)
        out["cameras"][c] = o
    return out


def _standard():
    """The gate's instruments, loaded from the file beside this one (this program runs with -I)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("mstwin_standard", os.path.join(HERE, "standard.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _read_probes():
    raw = sys.stdin.buffer.read(MAX_PROBES_BYTES + 1)
    if len(raw) > MAX_PROBES_BYTES or not raw.strip():
        raise ValueError("no probes, or probes too large")
    P = json.loads(raw.decode("utf-8"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    if not isinstance(P, dict) or P.get("format") != "mstwin-probes/1":
        raise ValueError("probes of an unknown format")
    return P


def _clean_value(v):
    if isinstance(v, dict):
        return {str(k): _clean_value(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean_value(x) for x in v]
    if isinstance(v, float) and not (math.isfinite(v) and abs(v) <= READING_MAX_M):
        return None
    return v


def _clean(rd):
    """Strict-JSON readings: a non-finite number, or one beyond the readings' range, becomes None; a ray's hit
    point with such a coordinate is a miss (None)."""
    rd = _clean_value(rd)
    if isinstance(rd, dict) and isinstance(rd.get("rays"), list):
        rd["rays"] = [None if (r is None or any(c is None for c in r)) else r for r in rd["rays"]]
    return rd


def _finite(v):
    """Every non-finite number made None (the result is strict JSON)."""
    if isinstance(v, dict):
        return {str(k): _finite(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_finite(x) for x in v]
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


def _peak_vm():
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmPeak:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


# the phases in which the hand-in's files are read and checked: (the contract's code of the phase, what it does)
PHASES = {"files": ("files", "reading the hand-in's files"), "xml": ("xml", "reading station.xml"),
          "compile": ("compile", "compiling station.xml and reading the compiled model"),
          "site": ("site_json", "reading site.json")}


def _phase(key, fn, *args):
    """one phase of the hand-in's check: a contract finding (Refused), a limit met (LimitMet) and a MemoryError pass
    on; any other exception met while the hand-in's files are read and checked is a contract finding under the
    phase's own code that names the phase and the exception's type (no message)"""
    try:
        return fn(*args)
    except (Refused, LimitMet, MemoryError):
        raise
    except Exception as exc:  # noqa: BLE001 - a hand-in the check could not read is the hand-in's finding
        code, what = PHASES[key]
        raise Refused(code, "%s stopped on %s: the contract's check of this phase could not complete"
                      % (what, type(exc).__name__))


def _travel_on_axis(desc, C):
    tv = desc["site"]["travel_direction"]
    n = math.sqrt(sum(v * v for v in tv))
    ax = desc["belt"]["axis"]
    cosang = sum(a * b for a, b in zip(tv, ax)) / n if n > 1e-9 else -1.0
    if math.degrees(math.acos(max(-1.0, min(1.0, cosang)))) > C["site_json"]["travel_vs_joint_axis_deg"]:
        raise Refused("site_json", "travel_direction is not the axis of %s" % C["names"]["belt_joint"])


def check(root, C, P=None):
    """The hand-in's description (and, with probes, its readings); raises Refused or LimitMet. An exception other
    than these met while the hand-in's files are read and checked is the phase's contract finding (`_phase`); one
    met by the gate's instruments is ``measure``."""
    _phase("files", check_files, root, C)
    _phase("xml", check_xml, root, C)
    desc = _phase("compile", describe, root, C)
    desc["site"] = _phase("site", read_site, root, C)
    _phase("site", _travel_on_axis, desc, C)
    std = _standard()
    try:
        if P is not None:
            desc["readings"] = _clean(std.measure(desc, P))
        else:
            # the format check exercises the instruments on probes made from the hand-in itself
            desc["exercise"] = {"probes": "own geometry", "ok": True}
            _clean(std.measure(desc, std.self_probes(desc)))
    except MemoryError:
        raise
    except Exception as exc:  # noqa: BLE001 - the instruments failed on this hand-in
        raise Refused("measure", "the gate's instruments failed on this twin (%s)" % type(exc).__name__)
    return desc


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = [a for a in argv[1:] if a.startswith("--")]
    root, out = args[0], args[1]
    res = {"format": FORMAT, "ok": False}
    for f in flags:
        if f.startswith("--limit-scale="):
            try:
                k = float(f.split("=", 1)[1])
            except ValueError:
                continue
            if math.isfinite(k) and 1.0 <= k <= 100.0:
                LIMIT_SCALE[0] = k
    P = None
    if "--probes" in flags:
        try:
            P = _read_probes()
        except (ValueError, UnicodeDecodeError, OSError) as exc:
            res.update(error="internal", detail="the probes could not be read: %s" % type(exc).__name__)
    C = None
    if res.get("error") is None:
        try:
            C = _contract()
            desc = check(root, C, P)
            desc["stats"]["nmesh_collision"] = len(desc.get("meshes") or [])
            desc.pop("meshes", None)
            res.update(desc)
            res["ok"] = True
        except Refused as exc:
            res.update(error=exc.code, detail=exc.detail)
        except LimitMet as exc:
            res.update(error="limit", limit=exc.limit, detail=exc.detail)
        except MemoryError:
            res = {"format": FORMAT, "ok": False, "error": "limit", "limit": "child_address_space_bytes",
                   "detail": "the run met the address-space limit"}
    stats = res.setdefault("stats", {}) if res.get("ok") else res.setdefault("run", {})
    stats["cpu_s"] = round(time.process_time(), 3)
    stats["peak_vm_bytes"] = _peak_vm()
    text = json.dumps(_finite(res), allow_nan=False)
    cap = int(C["limits"]["output_bytes"]) if C else 64 << 20
    if len(text) > cap:
        text = json.dumps({"format": FORMAT, "ok": False, "error": "limit", "limit": "output_bytes",
                           "detail": "the description is larger than %d bytes" % cap})
    os.makedirs(out, exist_ok=True)
    tmp = os.path.join(out, "desc.json.tmp")
    with open(tmp, "w") as fh:
        fh.write(text)
    os.replace(tmp, os.path.join(out, "desc.json"))
    sys.stdout.write(json.dumps({"ok": res["ok"], "error": res.get("error"), "limit": res.get("limit")}) + "\n")
    if not res["ok"] and res.get("error") in ("limit", "measure"):
        # a limit met or the instruments failed: the works run the child once more
        return LIMIT_EXIT
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
