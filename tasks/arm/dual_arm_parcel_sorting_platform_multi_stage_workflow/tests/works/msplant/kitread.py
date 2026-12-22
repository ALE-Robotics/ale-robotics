"""The robot's structure as it follows from a kit (`kit.json`): rigid links, the joint tree, module data per joint.

A kit lists bodies (each with its pose at the design zero in the robot frame R, `T_design_arm`), units (what the
works pre-assemble), mates (a part fastened to a carrier), joints (a module's rotor turning against its case) and
bearings (passive hinges). Once assembled, bodies joined by a unit's fixed parent link, by a mate or by a co-weld
move together: they form one LINK. The joints join links into a tree rooted at the base unit. Nothing here depends
on body names, joint counts or a particular design: all of it is read from the kit.

`structure(kit)` returns a `Structure`:
  bodies       kit body names in the kit's order
  link_of      body -> link index
  links        list of {"bodies", "root", "joint", "parent", "arm"} (link 0 = the base)
  tree         body -> (parent body or None, edge kind, edge data) along a spanning tree from the base root
  joint_order  per arm the joints from the base outward
  joint        joint name -> {"arm", "index", "hinge_body", "case_body", "prox_link", "dist_link", "anchor", "axis",
                              "range", "motor", "hinge", "sense"}
"""
import json
import os

import numpy as np

ARMS = ("left", "right")


class KitError(ValueError):
    """A kit that the plant cannot build a robot from (the message names the item)."""


def load_kit(kit_dir):
    with open(os.path.join(kit_dir, "kit.json"), "r", encoding="utf-8") as f:
        kit = json.load(f)
    return kit


def T_of(bb):
    T = np.asarray(bb["T_design_arm"], float)
    if T.shape != (4, 4):
        raise KitError("a body's T_design_arm is a 4x4 matrix")
    return T


def inv(T):
    Ti = np.eye(4)
    Ti[:3, :3] = T[:3, :3].T
    Ti[:3, 3] = -T[:3, :3].T @ T[:3, 3]
    return Ti


class _UF:
    def __init__(self, names):
        self.p = {n: n for n in names}

    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


class Structure:
    pass


def _side_of_joint(kit, jn):
    js = kit["joints"][jn]
    side = js.get("side")
    if side in ARMS:
        return side
    hb = [b for b, bb in kit["bodies"].items() if (bb.get("joint") or {}).get("name") == jn]
    if hb and kit["bodies"][hb[0]].get("side") in ARMS:
        return kit["bodies"][hb[0]]["side"]
    raise KitError(f"joint {jn}: no arm side")


def structure(kit):
    bodies = list(kit["bodies"].keys())
    B = kit["bodies"]
    joints = kit.get("joints") or {}
    bearings = kit.get("bearings") or {}
    if not joints:
        raise KitError("the kit has no joints")
    uf = _UF(bodies)
    edges = {b: [] for b in bodies}          # undirected edges: (other, kind, data)

    def add_edge(a, b, kind, data):
        edges[a].append((b, kind, data))
        edges[b].append((a, kind, data))

    hinge_body = {}
    for bn, bb in B.items():
        js = bb.get("joint")
        par = bb.get("parent")
        if js is None:
            if par:
                if par not in B:
                    raise KitError(f"body {bn}: unknown parent {par}")
                uf.union(par, bn)
                add_edge(par, bn, "fixed", {"carrier": par, "part": bn})
            continue
        name = js.get("name")
        if name in joints:
            if name in hinge_body:
                raise KitError(f"joint {name}: two hinge bodies")
            hinge_body[name] = bn
            if not par or par not in B:
                raise KitError(f"joint {name}: the hinge body {bn} has no case body")
        elif name in bearings:
            pass                                 # a passive bearing: the body is held by a co-weld (below)
        else:
            raise KitError(f"body {bn}: joint {name} is neither a joint nor a bearing of the kit")
    for mm in kit.get("mates") or []:
        c, p = mm["carrier"], mm["part"]
        if c not in B or p not in B:
            raise KitError(f"mate {mm.get('id')}: unknown body")
        uf.union(c, p)
        add_edge(c, p, "mate", {"mate": mm["id"], "carrier": c, "part": p})
        for cw in mm.get("co_welds") or []:
            uf.union(cw["carrier"], cw["part"])
            add_edge(cw["carrier"], cw["part"], "coweld", {"mate": mm["id"], "carrier": cw["carrier"], "part": cw["part"]})
    # a bearing body that no co-weld holds turns freely: not a robot the plant models
    for bn, bb in B.items():
        js = bb.get("joint")
        if js is not None and js.get("name") in bearings:
            held = any(k == "coweld" for _, k, _ in edges[bn])
            if not held:
                raise KitError(f"body {bn}: a bearing body held by no co-weld")
    for jn in joints:
        if jn not in hinge_body:
            raise KitError(f"joint {jn}: no hinge body in the kit")
        hb = hinge_body[jn]
        add_edge(B[hb]["parent"], hb, "joint", {"joint": jn, "case": B[hb]["parent"], "rotor": hb})
    # root: the body without a parent in the fixed unit (free == false)
    roots = []
    for un, u in (kit.get("units") or {}).items():
        if not u.get("free", True):
            roots.append(u.get("root"))
    if len(roots) != 1 or roots[0] not in B:
        raise KitError("the kit needs exactly one fixed unit with a root body")
    root = roots[0]
    # spanning tree by breadth first search, joints after rigid edges at each level for a stable order
    order = {b: i for i, b in enumerate(bodies)}
    tree = {root: (None, None, None)}
    queue = [root]
    while queue:
        cur = queue.pop(0)
        nb = sorted(edges[cur], key=lambda e: (e[1] == "joint", order[e[0]]))
        for other, kind, data in nb:
            if other in tree:
                continue
            tree[other] = (cur, kind, data)
            queue.append(other)
    missing = [b for b in bodies if b not in tree]
    if missing:
        raise KitError(f"bodies not connected to the base: {missing[:5]}")
    # links: rigid groups; the base group first, then in the order joints are reached
    link_index = {}
    links = []
    gid_base = uf.find(root)
    link_index[gid_base] = 0
    links.append({"bodies": [], "root": root, "joint": None, "parent": None, "arm": None})
    joint_info = {}
    # traverse joints in tree order (breadth first)
    bfs = [root]
    seen = {root}
    jorder = []
    while bfs:
        cur = bfs.pop(0)
        for other, kind, data in sorted(edges[cur], key=lambda e: (e[1] == "joint", order[e[0]])):
            if other in seen:
                continue
            if tree.get(other, (None,))[0] != cur:
                continue
            seen.add(other)
            bfs.append(other)
            if kind == "joint":
                jorder.append((data["joint"], cur, other))
    for jn, prox_body, dist_body in jorder:
        gp, gd = uf.find(prox_body), uf.find(dist_body)
        if gd in link_index:
            raise KitError(f"joint {jn}: closes a loop")
        if gp not in link_index:
            raise KitError(f"joint {jn}: its proximal side is not reached")
        li = len(links)
        link_index[gd] = li
        side = _side_of_joint(kit, jn)
        links.append({"bodies": [], "root": dist_body, "joint": jn, "parent": link_index[gp], "arm": side})
        js = joints[jn]
        hb = hinge_body[jn]
        # sense: +1 when the module's own count (its rotor against its case, about the hinge body's axis) grows with
        # the joint angle (the distal link turning about the joint's axis); a rotor bolted to the proximal side, or a
        # hinge axis opposite to the joint axis, gives -1
        ax_h = np.asarray(B[hb]["joint"]["axis"], float)
        s0 = 1.0 if float(ax_h @ np.asarray(js["axis_arm"], float)) > 0 else -1.0
        if uf.find(hb) != gd:
            s0 = -s0
        joint_info[jn] = {"arm": side, "hinge_body": hb, "case_body": B[hb]["parent"], "prox_link": link_index[gp],
                          "dist_link": li, "prox_body": prox_body, "dist_body": dist_body,
                          "anchor": [float(v) for v in js["anchor_arm"]], "axis": [float(v) for v in js["axis_arm"]],
                          "range": [float(v) for v in js["range"]], "motor": js.get("motor"),
                          "hinge": dict(js.get("hinge") or {}), "sense": int(s0)}
    link_of = {}
    for b in bodies:
        g = uf.find(b)
        if g not in link_index:
            raise KitError(f"body {b}: in no link")
        link_of[b] = link_index[g]
        links[link_index[g]]["bodies"].append(b)
    for li, L in enumerate(links):
        if li and L["arm"] is None:
            raise KitError(f"link {li}: no arm")
    # per arm the joints from the base outward (each arm a serial chain)
    joint_order = {}
    for side in ARMS:
        chain = [jn for jn, _, _ in jorder if joint_info[jn]["arm"] == side]
        for a, b in zip(chain, chain[1:]):
            if joint_info[b]["prox_link"] != joint_info[a]["dist_link"]:
                raise KitError(f"arm {side}: joints {a} and {b} are not in series")
        if chain and joint_info[chain[0]]["prox_link"] != 0:
            raise KitError(f"arm {side}: the first joint does not start at the base")
        joint_order[side] = chain
        for i, jn in enumerate(chain):
            joint_info[jn]["index"] = i
    for jn in joints:
        if "index" not in joint_info[jn]:
            raise KitError(f"joint {jn}: not in an arm chain")
    S = Structure()
    S.bodies = bodies
    S.link_of = link_of
    S.links = links
    S.tree = tree
    S.root = root
    S.joint = joint_info
    S.joint_order = joint_order
    S.joints = [jn for side in ARMS for jn in joint_order[side]]
    S.arms = [a for a in ARMS if joint_order.get(a)]
    S.end_body = {}
    for side in S.arms:
        last = joint_order[side][-1]
        S.end_body[side] = links[joint_info[last]["dist_link"]]["root"]
    return S


def adjacent_link_pairs(S):
    """Pairs (i, j), i < j, of links joined by one joint, plus each link with itself."""
    pairs = set()
    for li in range(len(S.links)):
        pairs.add((li, li))
    for jn, ji in S.joint.items():
        a, b = sorted((ji["prox_link"], ji["dist_link"]))
        pairs.add((a, b))
    return pairs


def tool_spec(kit, S, side):
    """The tool of an arm: the body carrying it, the tool site's pose in that body, the camera's pose and optics.

    From the kit's tool of that arm when the kit has one (`kit["tools"]` keyed by the arm, by "<arm>_tool" or with an
    "arm" field): {"body", "site_pos" | "pos_m", "site_quat" | ("z_axis", "x_axis"), "camera": {"pos", "quat", "fovy",
    "resolution"}}; otherwise the end body of the arm with the end-effector module's published reference
    point (0.135 m out of the palm along the body's -z) and its published wrist-camera pose."""
    tools = kit.get("tools") or {}
    t = None
    if isinstance(tools, dict):
        t = tools.get(side) or tools.get(side + "_tool")
        if t is None:
            t = next((v for v in tools.values() if isinstance(v, dict) and v.get("arm") == side), None)
    body = S.end_body[side]
    site_pos = [0.0, 0.0, -0.135]
    site_quat = [0.0, 1.0, 0.0, 0.0]
    cam = {"pos": [0.018235698724, 0.0185484974467 * (1.0 if side == "left" else -1.0), -0.101449129513],
           "quat": [0.676215661106, -0.206761341879, -0.049327479509, -0.705371481522] if side == "left" else
                   [0.676215661106, 0.206761341879, -0.049327479509, 0.705371481522],
           "fovy": 52.9, "resolution": [960, 600]}
    if t:
        body = t.get("body") or body
        site_pos = list(t.get("site_pos") or t.get("pos_m") or site_pos)
        if t.get("site_quat"):
            site_quat = list(t["site_quat"])
        elif t.get("z_axis") and t.get("x_axis"):
            z = np.asarray(t["z_axis"], float)
            z = z / np.linalg.norm(z)
            x = np.asarray(t["x_axis"], float)
            x = x - z * float(x @ z)
            x = x / np.linalg.norm(x)
            from .geom import quat_from_R
            site_quat = [float(v) for v in quat_from_R(np.column_stack([x, np.cross(z, x), z]))]
        if t.get("camera"):
            cam = dict(cam)
            cam.update(t["camera"])
    if body not in kit["bodies"]:
        raise KitError(f"tool of {side}: unknown body {body}")
    return {"body": body, "site_pos": site_pos, "site_quat": site_quat, "camera": cam,
            "fingers": (t or {}).get("fingers")}


def park_posture(kit, S):
    """The park posture (joint -> rad): `kit["park"]` when given, else every joint at 0 clipped into its range."""
    park = kit.get("park") or {}
    if isinstance(park, dict) and "joints" in park:
        park = park["joints"]
    out = {}
    for jn in S.joints:
        lo, hi = S.joint[jn]["range"]
        v = float(park.get(jn, 0.0)) if isinstance(park, dict) else 0.0
        out[jn] = min(max(v, lo), hi)
    return out
