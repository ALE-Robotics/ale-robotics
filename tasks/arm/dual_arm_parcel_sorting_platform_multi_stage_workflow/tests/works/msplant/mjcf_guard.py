"""Reading a submitted MJCF file as data: an element and attribute whitelist, file references kept inside the hand-in,
numbers that are finite, and size caps. `check(path, root)` returns a list of problems (empty = acceptable); nothing
of the file is executed.

Numbers are a whitelist: an attribute the compiler reads as a number (NUMERIC_ATTRS) is accepted only when every
whitespace-separated item is a plain decimal number (NUMBER: digits, one optional point, an optional exponent) that
is finite as a double; anything else (nan, nan(...), inf, infinity in any spelling, hexadecimal, an overflowing
literal) is refused. An attribute that is neither NUMERIC_ATTRS nor TEXT_ATTRS is refused.
"""
import math
import os
import re
import xml.etree.ElementTree as ET

MAX_XML_BYTES = 8 << 20
MAX_ELEMENTS = 40000
# the model's files: a description of the largest legal kit reads every collision piece of the kit (the build
# standard's kit caps, `kit_files` of the standard the works install: `installed_caps`) and the two end effectors'
# own pieces (HANDS_FILES, HANDS_BYTES at most); never beyond what the works' caps on one hand-in leave beside
# robot.xml and calibration.json at their own caps (HANDIN_BYTES, HANDIN_FILES). CAPS holds that outer bound; the
# gate's parser is given the caps of the installed standard (`caps_from_standard`) and the engineer's checker the same
# numbers (its caps.json)
HANDIN_BYTES = 400 << 20
HANDIN_FILES = 5000
CALIBRATION_BYTES = 1 << 20
HANDS_FILES = 128
HANDS_BYTES = 8 << 20
MAX_FILE_BYTES = HANDIN_BYTES - MAX_XML_BYTES - CALIBRATION_BYTES
MAX_FILES = HANDIN_FILES - 2
MAX_MESHES = 5000
MAX_GEOMS = 6000
MAX_BODIES = 600
MAX_ATTR_BYTES = 1 << 20
MAX_STL_FACES = 200000
CAPS = {"robot_xml_bytes": MAX_XML_BYTES, "elements": MAX_ELEMENTS, "model_file_bytes": MAX_FILE_BYTES,
        "model_files": MAX_FILES, "meshes": MAX_MESHES, "geoms": MAX_GEOMS, "bodies": MAX_BODIES,
        "attribute_bytes": MAX_ATTR_BYTES, "stl_faces": MAX_STL_FACES}

CAPS_KEYS = tuple(sorted(CAPS))


class CapsUnavailable(RuntimeError):
    """The caps of the installed standard cannot be read (no kit package beside this one, or its standard names no
    complete `kit_files`): nothing prints, applies or delivers a second value in their place."""


def caps_from_standard(std):
    """The caps of a description hand-in under the build standard `std` (its `kit_files` {max_files, max_bytes}):
    the model's files and their bytes follow the kit's caps plus the two hands' own pieces, inside CAPS. A standard
    without both integers raises CapsUnavailable."""
    kf = (std or {}).get("kit_files") if isinstance(std, dict) else None
    kf = kf if isinstance(kf, dict) else {}
    mf, mb = kf.get("max_files"), kf.get("max_bytes")
    if not (isinstance(mf, int) and not isinstance(mf, bool) and mf > 0 and
            isinstance(mb, int) and not isinstance(mb, bool) and mb > 0):
        raise CapsUnavailable("the build standard names no kit_files {max_files, max_bytes}")
    c = dict(CAPS)
    c["model_files"] = min(int(mf) + HANDS_FILES, MAX_FILES)
    c["model_file_bytes"] = min(int(mb) + HANDS_BYTES, MAX_FILE_BYTES)
    return c


def installed_caps():
    """The caps under the standard the works install (the kit package's `standard.json`, read on the trusted side).
    Raises CapsUnavailable when no kit package is installed beside this one or its standard cannot be read: the
    gate, the documents' generators and the checker's caps.json all take this one value or fail."""
    try:
        from mskit.standard import load_standard
    except ImportError as exc:
        raise CapsUnavailable("the kit package's standard cannot be imported (%s)" % exc) from None
    return caps_from_standard(load_standard())


def valid_caps(caps):
    """`caps` when it is a complete table of positive integers no larger than CAPS, else None."""
    if not isinstance(caps, dict) or set(caps) != set(CAPS):
        return None
    for k, v in caps.items():
        if not isinstance(v, int) or isinstance(v, bool) or not 0 < v <= CAPS[k]:
            return None
    return dict(caps)


NUMBER = re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$")

ALLOWED = {
    "mujoco", "compiler", "option", "flag", "size", "visual", "global", "quality", "headlight", "map", "scale", "rgba",
    "statistic", "default", "asset", "mesh", "material", "texture", "worldbody", "body", "frame", "inertial", "joint",
    "geom", "site", "camera", "light", "contact", "exclude", "pair", "actuator", "general", "motor", "keyframe", "key",
}
FILE_ATTRS = {"file", "fileright", "fileleft", "fileup", "filedown", "filefront", "fileback"}
DIR_ATTRS = {"meshdir", "texturedir", "assetdir"}
FORBIDDEN_ATTRS = {
    "body": {"gravcomp", "mocap"},
    "joint": {"stiffness", "springref", "springdamper", "actuatorgravcomp"},
    "general": {"dyntype", "dynprm", "actdim", "actearly", "actlimited", "actrange", "cranklength", "cranksite",
                "slidersite", "tendon", "site", "body", "jointinparent", "refsite"},
    "motor": {"tendon", "site", "body", "jointinparent", "refsite"},
    "compiler": {"fusestatic"},
}

TEXT_ATTRS = {"name", "class", "childclass", "file", "fileright", "fileleft", "fileup", "filedown", "filefront",
              "fileback", "meshdir", "texturedir", "assetdir", "mesh", "material", "texture", "hfield", "joint",
              "joint1", "joint2", "body", "body1", "body2", "geom1", "geom2", "site", "target", "prefix", "model",
              "content_type", "type", "mode", "builtin", "mark", "integrator", "cone", "jacobian", "solver", "angle",
              "coordinate", "eulerseq", "inertiafromgeom", "limited", "forcelimited", "ctrllimited",
              "actuatorfrclimited", "autolimits", "balanceinertia", "discardvisual", "fusestatic", "biastype",
              "gaintype", "dyntype", "tendon", "slidersite", "cranksite", "refsite", "key", "fitaabb", "inertia",
              "shellinertia", "convexhull", "strippath", "usethread", "alignfree", "exactmeshinertia",
              "smoothnormal", "enable", "disable", "memory", "orthographic", "ellipsoidinertia", "bvactive",
              "directional", "castshadow", "active", "hflip", "vflip", "colorspace", "gridlayout", "texuniform",
              "fluidshape", "saveinertial", "maxhullvert", "lengthrange", "contact", "constraint", "equality",
              "frictionloss", "passive", "gravity", "clampctrl", "warmstart", "filterparent", "actuation", "refsafe",
              "sensor", "midphase", "eulerdamp", "autoreset", "nativeccd", "island", "multiccd", "override",
              "energy", "fwdinv", "invdiscrete", "sleep", "spring", "damper", "rgb1", "rgb2", "markrgb"}
TEXT_ATTRS -= {"lengthrange", "maxhullvert", "rgb1", "rgb2", "markrgb", "gravity", "frictionloss"}

NUMERIC_ATTRS = {
    # compiler, option, size, statistic
    "boundmass", "boundinertia", "settotalmass", "inertiagrouprange", "timestep", "apirate", "impratio",
    "tolerance", "ls_tolerance", "noslip_tolerance", "ccd_tolerance", "gravity", "wind", "magnetic", "density",
    "viscosity", "o_margin", "o_solref", "o_solimp", "o_friction", "iterations", "ls_iterations",
    "noslip_iterations", "ccd_iterations", "sdf_iterations", "sdf_initpoints", "actuatorgroupdisable", "njmax",
    "nconmax", "nstack", "nuserdata", "nkey", "nuser_body", "nuser_jnt", "nuser_geom", "nuser_site", "nuser_cam",
    "nuser_tendon", "nuser_actuator", "nuser_sensor", "meaninertia", "meanmass", "meansize", "extent", "center",
    # visual
    "fovy", "ipd", "azimuth", "elevation", "linewidth", "glow", "realtime", "offwidth", "offheight", "shadowsize",
    "offsamples", "numslices", "numstacks", "numquads", "ambient", "diffuse", "specular", "stiffness",
    "stiffnessrot", "force", "torque", "alpha", "fogstart", "fogend", "znear", "zfar", "haze", "shadowclip",
    "shadowscale", "actuatortendon", "forcewidth", "contactwidth", "contactheight", "connect", "com", "camera",
    "light", "selectpoint", "jointlength", "jointwidth", "actuatorlength", "actuatorwidth", "framelength",
    "framewidth", "slidercrank", "frustum", "fog", "actuatornegative", "actuatorpositive", "contactpoint",
    "contactforce", "contactfriction", "contacttorque", "contactgap", "rangefinder", "crankbroken", "bv",
    # assets
    "vertex", "normal", "texcoord", "face", "refpos", "refquat", "scale", "maxhullvert", "params", "texrepeat",
    "emission", "shininess", "reflectance", "metallic", "roughness", "rgba", "rgb1", "rgb2", "markrgb", "random",
    "width", "height", "gridsize", "nchannel",
    # bodies, frames, inertials
    "pos", "quat", "axisangle", "xyaxes", "zaxis", "euler", "user", "mass", "diaginertia", "fullinertia",
    # joints
    "group", "axis", "solreflimit", "solimplimit", "solreffriction", "solimpfriction", "range", "actuatorfrcrange",
    "margin", "ref", "armature", "damping", "frictionloss",
    # geoms, sites, cameras, lights
    "contype", "conaffinity", "condim", "priority", "size", "friction", "solmix", "solref", "solimp", "gap",
    "fromto", "fitscale", "fluidcoef", "resolution", "focal", "focalpixel", "principal", "principalpixel",
    "sensorsize", "dir", "attenuation", "cutoff", "exponent", "bulbradius", "intensity",
    # actuators
    "ctrlrange", "forcerange", "lengthrange", "gear", "gainprm", "biasprm", "kp", "kv",
    # keyframes
    "time", "qpos", "qvel", "act", "mpos", "mquat", "ctrl",
}
NUMERIC_ATTRS -= TEXT_ATTRS


def bad_number_token(v):
    """The first item of a numeric attribute's value that is not a plain finite decimal number, or None."""
    for tok in v.split():
        if not NUMBER.match(tok):
            return tok
        try:
            x = float(tok)
        except ValueError:
            return tok
        if not math.isfinite(x):
            return tok
    return None


def _nonfinite_token(v):
    return bad_number_token(v)


def stl_problem(path, shown, max_faces=MAX_STL_FACES):
    """The problem of a mesh file read as STL (the simulator reads binary STL only, 1 to MAX_STL_FACES faces: the
    80-byte header, the face count, 50 bytes per face), or None."""
    import struct
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(84)
    except OSError:
        return "<mesh> file %r cannot be read" % shown
    if len(head) < 84:
        return "<mesh> file %r is not a binary STL file" % shown
    n = struct.unpack("<I", head[80:84])[0]
    if size != 84 + 50 * n:
        return "<mesh> file %r is not a binary STL file (its size does not match its face count)" % shown
    if not 1 <= n <= max_faces:
        return "<mesh> file %r: a binary STL file holds 1 to %d faces, this one %d" % (shown, max_faces, n)
    return None


def _inside(root, rel):
    if not rel or os.path.isabs(rel) or "\\" in rel:
        return False
    parts = rel.replace("\\", "/").split("/")
    if any(p in ("..",) for p in parts):
        return False
    full = os.path.realpath(os.path.join(root, rel))
    r = os.path.realpath(root)
    return full == r or full.startswith(r + os.sep)


def check(path, root, caps=None):
    """Problems of the MJCF file `path` whose files must lie under `root` (a list of strings). `caps`: the table of
    caps to apply (`caps_from_standard`, `installed_caps`, a checker's caps.json); a table that is not valid raises
    ValueError; None applies the outer bound CAPS (the gate and the checker always pass their table)."""
    if caps is None:
        C = CAPS
    else:
        C = valid_caps(caps)
        if C is None:
            raise ValueError("not a valid table of caps")
    probs = []
    try:
        size = os.path.getsize(path)
    except OSError:
        return ["robot.xml is missing"]
    if size > C["robot_xml_bytes"]:
        return ["robot.xml is larger than %d bytes" % C["robot_xml_bytes"]]
    with open(path, "rb") as f:
        raw = f.read()
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        return ["robot.xml declares a document type or entities"]
    try:
        tree = ET.fromstring(raw)
    except ET.ParseError as exc:
        return ["robot.xml is not well-formed XML (%s)" % exc]
    if tree.tag != "mujoco":
        return ["the root element is not <mujoco>"]
    n = 0
    meshes = geoms = bodies = 0
    dirs = {"meshdir": "", "texturedir": "", "assetdir": ""}
    for comp in tree.iter("compiler"):
        for a in DIR_ATTRS:
            if a in comp.attrib:
                v = comp.attrib[a]
                if v not in ("", ".") and not _inside(root, v):
                    probs.append("compiler %s points outside the hand-in" % a)
                dirs[a] = v
    total_file = 0
    n_files = 0
    for el in tree.iter():
        n += 1
        if n > C["elements"]:
            probs.append("more than %d elements" % C["elements"])
            break
        tag = el.tag
        if not isinstance(tag, str) or tag not in ALLOWED:
            probs.append("element <%s> is not accepted" % tag)
            continue
        bad = FORBIDDEN_ATTRS.get(tag, set()) & set(el.attrib)
        if bad:
            probs.append("<%s> attribute(s) %s are not accepted" % (tag, sorted(bad)))
        if tag == "joint" and el.attrib.get("type", "hinge") not in ("hinge",):
            probs.append("joint %s: only hinge joints are accepted" % el.attrib.get("name", "?"))
        if tag == "mesh":
            meshes += 1
        if tag == "geom":
            geoms += 1
        if tag == "body":
            bodies += 1
        for a in FILE_ATTRS & set(el.attrib):
            v = el.attrib[a]
            base = dirs["meshdir"] if tag == "mesh" else dirs["texturedir"] if tag == "texture" else ""
            base = base or dirs["assetdir"]
            rel = os.path.join(base, v) if base not in ("", ".") else v
            if not _inside(root, rel):
                probs.append("<%s> file %r lies outside the hand-in" % (tag, v))
                continue
            full = os.path.join(root, rel)
            if not os.path.isfile(full) or os.path.islink(full):
                probs.append("<%s> file %r is not a regular file of the hand-in" % (tag, v))
                continue
            total_file += os.path.getsize(full)
            n_files += 1
            if tag == "mesh" and v.lower().endswith(".stl"):
                sp = stl_problem(full, v, C["stl_faces"])
                if sp:
                    probs.append(sp)
        for k, v in el.attrib.items():
            if len(v) > C["attribute_bytes"]:
                probs.append("an attribute longer than %d bytes" % C["attribute_bytes"])
                continue
            if k in TEXT_ATTRS or tag == "flag":
                continue
            if k not in NUMERIC_ATTRS:
                probs.append("<%s> attribute %r is not accepted" % (tag, str(k)[:40]))
                continue
            bad = bad_number_token(v)
            if bad is not None:
                probs.append("<%s %s=...>: %r is not a finite plain number" % (tag, k, bad[:20]))
    if tree.find("worldbody") is None:
        probs.append("no <worldbody>")
    if meshes > C["meshes"]:
        probs.append("more than %d meshes" % C["meshes"])
    if geoms > C["geoms"]:
        probs.append("more than %d geoms" % C["geoms"])
    if bodies > C["bodies"]:
        probs.append("more than %d bodies" % C["bodies"])
    if n_files > C["model_files"]:
        probs.append("the model reads more than %d files" % C["model_files"])
    if total_file > C["model_file_bytes"]:
        probs.append("the model's files exceed %d bytes" % C["model_file_bytes"])
    return probs


def write_caps(folder):
    """Writes caps.json (the caps of `installed_caps`) into `folder`; returns its path. When the caps cannot be read
    it raises CapsUnavailable and writes nothing."""
    import json
    text = json.dumps(installed_caps(), indent=1, sort_keys=True) + "\n"
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "caps.json")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        print("python -m msplant.mjcf_guard <folder>: writes caps.json there")
        sys.exit(2)
    print(write_caps(sys.argv[1]))
