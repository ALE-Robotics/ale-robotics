"""The works' compiler: a design release (`ms-design/1`) -> an assembly kit (`ms-kit/1`).

    report = compile_release(release_dir, out_dir)      # writes out_dir/kit.json, meshes/visual, meshes/collision, parts
    report["measure"]   per body: the measurements the review judges (closure, wall, mass, pieces' route and fit)
    report["kit"]       the kit dict as written

Everything physical comes from the solids, the materials of the standard and the catalogue: masses, centres and
inertias; the output flange bodies; back-drive; mate tolerances and weights. The same release gives a byte-identical
kit (fixed sampling seeds, CoACD with a fixed seed, ordered output).

    python -m mskit.compile <release_dir> <out_dir>
"""
import hashlib
import json
import math
import os
import shutil
import sys
import time

import numpy as np
import trimesh

from . import catalogue as catmod
from . import design as dmod
from . import geometry as G
from . import standard as stdmod
from .kitschema import FORMAT as KIT_FORMAT

ROTOR_INERTIA = [2e-06, 2e-06, 4e-06]
BEARING_HINGE = {"frictionloss": 0.02, "damping": 0.001, "armature": 0.0}


def release_digest(release_dir):
    """sha256 over the release's regular files: sorted lines `path NUL size NUL sha256`"""
    lines = []
    for root, _dirs, files in os.walk(release_dir):
        for f in files:
            p = os.path.join(root, f)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            rel = os.path.relpath(p, release_dir).replace(os.sep, "/")
            with open(p, "rb") as fh:
                h = hashlib.sha256(fh.read()).hexdigest()
            lines.append("%s\0%d\0%s" % (rel, os.path.getsize(p), h))
    return hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()


_SOLID_POOL = []
_SOLID_LOCK = __import__("threading").Lock()


def solid_library():
    """the solid-modelling library with its pool of worker threads held to one thread, from whichever thread of the
    process it is first asked for: the pool is sized once, at the library's first operation, from the processors the
    process's main thread may run on, so that first operation runs with both the calling thread and the process's
    main thread held to one processor, and both are given their processors back at once (a compile then keeps no idle
    worker threads, whatever the host has and whichever thread compiles)"""
    import manifold3d as mf
    with _SOLID_LOCK:
        if not _SOLID_POOL:
            have = hasattr(os, "sched_getaffinity")
            held = []
            try:
                if have:
                    for tid in (0, os.getpid()):
                        mask = os.sched_getaffinity(tid)
                        if len(mask) > 1:
                            os.sched_setaffinity(tid, {min(mask)})
                            held.append((tid, mask))
                (mf.Manifold.cube([1.0, 1.0, 1.0]) ^ mf.Manifold.cube([0.5, 0.5, 0.5])).to_mesh()
            finally:
                for tid, mask in reversed(held):
                    os.sched_setaffinity(tid, mask)
            _SOLID_POOL.append(True)
    return mf


def split_pieces(hulls, rule):
    """convex pieces whose two larger extents both exceed the rule's cell size cut into the cells of a box grid of that
    size (each cut a convex piece); smaller pieces unchanged"""
    mf = solid_library()
    cell = float(rule["cell_m"])
    out = []
    for h in hulls:
        ext = np.sort(np.asarray(h.extents, float))
        if not (ext[1] > cell and ext[2] > cell):
            out.append(h)
            continue
        lo, hi = h.bounds
        n = np.maximum(1, np.ceil((hi - lo) / cell - 1e-9)).astype(int)
        step = (hi - lo) / n
        man = mf.Manifold.hull_points(np.asarray(h.vertices, np.float64))
        for i in range(n[0]):
            for j in range(n[1]):
                for k in range(n[2]):
                    c0 = lo + step * np.array([i, j, k])
                    box = mf.Manifold.cube(list(step + 1e-9)).translate(list(c0))
                    part = (man ^ box).to_mesh()
                    V = np.asarray(part.vert_properties)[:, :3]
                    if len(V) < 4:
                        continue
                    t = trimesh.Trimesh(V, np.asarray(part.tri_verts), process=True)
                    if G.piece_problem(t) is None and t.volume > float(rule["min_volume_m3"]):
                        out.append(t.convex_hull)
    return out


class UnionFind(object):
    def __init__(self, items):
        self.p = {i: i for i in items}

    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # the smaller name becomes the root: independent of the order of the calls
            if rb < ra:
                ra, rb = rb, ra
            self.p[rb] = ra


def _T(t):
    T = np.eye(4)
    T[:3, 3] = t
    return T


def _r(x, n):
    return np.round(np.asarray(x, float), n).tolist()


class Compiler(object):
    def __init__(self, release_dir, out_dir, catalogue=None, standard=None, log=None, coacd_cache=None):
        self.rel_dir, self.out = release_dir, out_dir
        self.cat = catalogue or catmod.load_catalogue()
        self.std = standard or stdmod.load_standard()
        self.log = log or (lambda *a: None)
        self.cache = coacd_cache
        self.t0 = time.time()

    # ------------------------------------------------------------------ structure
    def structure(self):
        d = self.d
        self.names = dmod.all_bodies(d)
        self.unit = {b: dmod.body_unit(d, b) for b in self.names}
        self.parent = {b: dmod.body_parent(d, b) for b in self.names}
        # the hinge each body carries: (joint name, kind) kind = joint | bearing
        self.hinge = {}
        for j, jj in d["joints"].items():
            if jj["drive"] == "flange":
                self.hinge[d["modules"][jj["module"]]["output_body"]] = (j, "joint")
            else:
                self.hinge[jj["hinge_body"]] = (j, "joint")
        for bn, br in (d.get("bearings") or {}).items():
            self.hinge[br["child"]] = (bn, "bearing")
        # rigid links: fixed parent-child pairs, fastened mates, co-welds
        uf = UnionFind(sorted(self.names))
        for b, p in self.parent.items():
            if p is not None and b not in self.hinge:
                uf.union(b, p)
        for mm in d["mates"]:
            if mm["kind"] == "flange":
                uf.union(d["modules"][mm["module"]]["output_body"], mm["body"])
            else:
                uf.union(mm["carrier"], mm["part"])
            for cw in mm.get("co_welds") or []:
                uf.union(cw["carrier"], cw["part"])
        root = {b: uf.find(b) for b in self.names}
        # the links' names: "base_link" for the base unit's link, "<a>_link<i>" for the distal link of joint <a>_j<i>
        base_root = root.get("base")
        names_of = {}
        for j, jj in d["joints"].items():
            r_ = root[jj["bodies"][1]]
            names_of.setdefault(r_, j.replace("_j", "_link", 1) if "_j" in j else j + "_link")
        if base_root is not None:
            names_of.setdefault(base_root, "base_link")
        self.link = {b: names_of.get(root[b], root[b]) for b in self.names}
        # the links the joints join; a link's origin = the pivot of the joint that moves it
        self.link_origin = {}
        self.inbound = {}
        self.structure_problems = []
        for j, jj in d["joints"].items():
            dl = self.link[jj["bodies"][1]]
            if self.link[jj["bodies"][0]] == dl:
                self.structure_problems.append("release.joints: joint %s joins %s and %s, which the release fastens into one rigid "
                                               "link (%s)" % (j, jj["bodies"][0], jj["bodies"][1], dl))
            if dl in self.inbound:
                self.structure_problems.append("release.joints: the link of %s is moved by %s and by %s (every link is moved by one "
                                               "joint)" % (jj["bodies"][1], self.inbound[dl], j))
            self.inbound[dl] = j
            self.link_origin[dl] = np.asarray(jj["pivot"], float)
        for b in self.names:
            self.link_origin.setdefault(self.link[b], np.zeros(3))
        # arm of each body: declared, else that of the joints touching its link (one arm only)
        self.arm_of_joint = {j: a for a, js in d["arms"].items() for j in js}
        touch = {}
        for j, jj in d["joints"].items():
            for b in jj["bodies"]:
                touch.setdefault(self.link[b], set()).add(self.arm_of_joint[j])
        self.arm = {}
        for b in self.names:
            decl = None
            if b in d["bodies"]:
                decl = d["bodies"][b].get("arm")
            elif b in d["modules"]:
                decl = d["modules"][b].get("arm") or self.arm_of_joint.get(d["modules"][b].get("joint"))
            elif b in d["end_effectors"]:
                decl = d["end_effectors"][b].get("arm")
            else:
                for c, m in d["modules"].items():
                    if m.get("output_body") == b:
                        decl = self.arm_of_joint.get(m.get("joint"))
                for h, e in d["end_effectors"].items():
                    if e.get("drive_body") == b:
                        decl = e.get("arm")
            if decl is None:
                s = touch.get(self.link[b], set())
                decl = next(iter(s)) if len(s) == 1 else None
            self.arm[b] = decl
        # the unit tree: every mate joins two units; the moved unit is the one farther from the base
        self.units = {}
        for b in self.names:
            self.units.setdefault(self.unit[b], []).append(b)
        base = self.std["topology"]["base_unit"]
        edges = []
        for mm in d["mates"]:
            a, b2 = self._mate_bodies(mm)
            edges.append((mm["id"], self.unit[a], self.unit[b2]))
        depth = {base: 0}
        moved_by = {}
        frontier = [base]
        while frontier:
            nxt = []
            for u in frontier:
                for mid, ua, ub in edges:
                    for x, y in ((ua, ub), (ub, ua)):
                        if x == u and y not in depth:
                            depth[y] = depth[u] + 1
                            moved_by[y] = mid
                            nxt.append(y)
            frontier = nxt
        self.depth, self.moved_by = depth, moved_by
        for u in self.units:
            if u not in depth:
                self.problems.append("units.%s: not joined to the base unit by mates" % u)
        mates_of_unit = {}
        for mid, ua, ub in edges:
            if ua == ub:
                self.problems.append("mates.%s: carrier and part in the same unit %r" % (mid, ua))
            far = ua if depth.get(ua, 1e9) > depth.get(ub, 1e9) else ub
            mates_of_unit.setdefault(far, []).append(mid)
        for u, ms in mates_of_unit.items():
            if len(ms) > 1:
                self.problems.append("units.%s: moved by %d mates (%s): the units must form a tree" % (u, len(ms), ", ".join(ms)))

    def _mate_bodies(self, mm):
        if mm["kind"] == "flange":
            return self.d["modules"][mm["module"]]["output_body"], mm["body"]
        return mm["carrier"], mm["part"]

    def origin(self, b):
        """a body's frame origin in R: the pivot of the joint that moves its link (the base link: the origin of R)"""
        return self.link_origin[self.link[b]]

    def check_excludes(self):
        """declared exclusions only between two bodies of one rigid link (never across a joint)"""
        out = []
        for pair in self.d.get("excludes") or []:
            a, b = pair
            if self.link[a] != self.link[b]:
                out.append("release.excludes: %s and %s are in different links (%s, %s): a release may declare an exclusion "
                           "only between two bodies of one rigid link" % (a, b, self.link[a], self.link[b]))
        return out

    # ------------------------------------------------------------------ the release's files, read once
    def preflight(self):
        """every solid and collision piece file of the release read and checked before anything is built: a file the
        works cannot take is a finding that names it"""
        from . import gateutil
        d, std = self.d, self.std
        scale = 1e-3 if d["solid_unit"] == "mm" else 1.0
        cap = std["solids"]["max_triangles_per_file"]
        dp = std["collision"]["designer_pieces"]
        P = []
        self.mesh_of = {}
        files = []
        for b, bb in d["bodies"].items():
            for s in bb["solids"]:
                files.append((s["file"], "solid", b))
            for f in bb.get("collision") or []:
                files.append((f, "piece", b))
        for c, m in d["modules"].items():
            for f in m.get("collision") or []:
                files.append((f, "piece", c))
        for h, e in d["end_effectors"].items():
            for part in ("hand", "drive"):
                for f in (e.get("collision") or {}).get(part) or []:
                    files.append((f, "piece", h if part == "hand" else e["drive_body"]))
        for f, kind, b in files:
            if f in self.mesh_of:
                continue
            gateutil.at("reading the %s files of body %s" % (kind, b), f)
            try:
                m = G.load_mesh(dmod.safe_join(self.rel_dir, f), scale, max_triangles=cap)
            except (ValueError, OSError) as e:
                if gateutil.allocation_refused(e):
                    raise MemoryError(str(e)[:200])     # the works' memory limit: never a finding on the file
                # a ValueError holds the works' own words on the file; the system's own error text can name a path
                why = gateutil.own_error_text(e) if isinstance(e, OSError) else e
                P.append("release.files: %s (body %s): the works cannot take this file: %s" % (f, b, why))
                continue
            if kind == "piece":
                if len(m.vertices) > dp["max_vertices_per_piece"]:
                    P.append("release.files: %s (body %s): a collision piece of %d vertices (cap %d)" % (f, b, len(m.vertices), dp["max_vertices_per_piece"]))
                    continue
                why = G.piece_problem(m)
                if why:
                    P.append("release.files: %s (body %s): not a usable collision piece: %s" % (f, b, why))
                    continue
            self.mesh_of[f] = m
        return P

    # ------------------------------------------------------------------ meshes and masses
    def structural(self, b):
        bb = self.d["bodies"][b]
        scale = 1e-3 if self.d["solid_unit"] == "mm" else 1.0
        by_mat, items, meas = {}, [], []
        from . import gateutil
        for i, s in enumerate(bb["solids"]):
            gateutil.at("measuring the solids of body %s" % b, s["file"])
            m = self.mesh_of[s["file"]].copy()
            cl = G.closure(m)
            mat = s["material"]
            kind = s.get("kind", "made")
            rho = self.std["materials"][mat]["density_kg_m3"]
            entry = {"solid": i, "file": s["file"], "material": mat, "kind": kind, "triangles": int(len(m.faces)),
                     "closure": cl, "mass_kg": rho * max(cl["volume_m3"], 0.0)}
            if kind == "made":
                wall = self.std["materials"][mat]["min_wall_m"] - self.std["solids"]["min_wall"]["tolerance_m"]
                try:
                    t = G.wall_thickness(m, n=self.std["solids"]["min_wall"]["samples_per_solid"], seed=i)
                except MemoryError:
                    raise                   # the works' memory limit: never a default
                except Exception as e:  # noqa: BLE001 - the ray engine could not measure: the rule fails, saying so
                    t, why = None, "the wall measurement did not complete (%s)" % type(e).__name__
                else:
                    fin = t[np.isfinite(t)]
                    why = None if len(fin) >= 0.5 * max(len(t), 1) else (
                        "the wall measurement did not complete (%d of %d rays met the solid's far side)" % (len(fin), len(t)))
                if why:
                    entry["wall"] = {"thin_share": None, "unmeasured": why, "p1_m": None,
                                     "min_wall_m": self.std["materials"][mat]["min_wall_m"]}
                else:
                    entry["wall"] = {"thin_share": G.thin_share(t, wall), "p1_m": float(np.percentile(fin, 1)) if len(fin) else None,
                                     "min_wall_m": self.std["materials"][mat]["min_wall_m"]}
            meas.append(entry)
            by_mat.setdefault(mat, []).append(m)
            items.append((m, rho, None))
        return by_mat, items, meas

    def module_mesh(self, c):
        m = self.d["modules"][c]
        mod = self.cat["joint_modules"][m["catalogue_id"]]
        T = dmod.module_T(m["pose"])
        mesh = G.load_mesh(catmod.mesh_path(self.cat, mod["geometry"]["case_mesh"]))
        mesh.apply_transform(T)
        return mesh, T, mod

    def ee_meshes(self, h):
        e = self.d["end_effectors"][h]
        ee = self.cat["end_effectors"][e["catalogue_id"]]
        T = dmod.module_T(e["pose"])
        hand = {}
        for mat, f in ee["bodies"]["hand"]["meshes"].items():
            mm = G.load_mesh(catmod.mesh_path(self.cat, f))
            mm.apply_transform(T)
            hand[mat] = mm
        drive = {}
        for mat, f in ee["bodies"]["drive"]["meshes"].items():
            mm = G.load_mesh(catmod.mesh_path(self.cat, f))
            mm.apply_transform(T)
            drive[mat] = mm
        return hand, drive, T, ee

    # ------------------------------------------------------------------ collision pieces
    def pieces(self, b, solids_R, given, catalogue_dir, T_cat):
        """(files written, route, fit): the release's pieces (in R) when they fit, else the catalogue's (modules), else
        the works' decomposition; every file the kit holds is written by the works in canonical form, in the body frame"""
        from . import gateutil
        o = self.origin(b)
        dp = self.std["collision"]["designer_pieces"]
        out_files = []
        union = trimesh.util.concatenate(solids_R) if solids_R else None
        loose = self.unit[b] != self.std["topology"]["base_unit"]
        if given:
            gateutil.at("fitting the collision pieces of body %s" % b, given[0])
            hulls, bad = [], None
            for f in given:
                hulls.append(self.mesh_of[f].convex_hull)
            if len(given) > dp["max_pieces_per_body"]:
                bad = "%d pieces (cap %d)" % (len(given), dp["max_pieces_per_body"])
            fit = (G.piece_cover(union, hulls, n=dp["samples"], seed=7, near_m=dp["near_m"]) if union is not None else
                   {"cover_m": float("inf"), "far_share": 1.0, "overhang_m": float("inf")})
            ok = (bad is None and fit["far_share"] <= dp["max_far_share"] and fit["cover_m"] <= dp["max_cover_m"]
                  and fit["overhang_m"] <= dp["max_overhang_m"])
            fit["refused"] = None if ok else (bad or (
                "%.1f %% of the body's surface farther than %.0f mm from the pieces (max %.0f %%), its farthest point %.1f mm "
                "away (max %.0f mm), a piece reaching %.1f mm outside the body (max %.0f mm)" % (
                    100 * fit["far_share"], 1000 * dp["near_m"], 100 * dp["max_far_share"], 1000 * fit["cover_m"],
                    1000 * dp["max_cover_m"], 1000 * fit["overhang_m"], 1000 * dp["max_overhang_m"])))
            if ok:
                for i, h in enumerate(hulls):
                    h = h.copy()
                    h.apply_translation(-o)
                    rel = "meshes/collision/%s_%03d.stl" % (b, i)
                    G.write_stl(h, os.path.join(self.out, rel))
                    out_files.append(rel)
                return out_files, "designer", fit
            designer_fit = fit
        else:
            designer_fit = None
        if catalogue_dir is not None:
            hulls = []
            for f in catmod.collision_files(self.cat, catalogue_dir):
                h = G.load_mesh(f)
                h.apply_transform(T_cat)
                hulls.append(h)
            route = "catalogue"
        else:
            hulls = self.coacd(b, union)
            route = "works"
        if loose:
            hulls = split_pieces(hulls, self.std["collision"]["split"])
        for i, h in enumerate(hulls):
            h = h.copy()
            h.apply_translation(-o)
            rel = "meshes/collision/%s_%03d.stl" % (b, i)
            G.write_stl(h, os.path.join(self.out, rel))
            out_files.append(rel)
        return out_files, route, designer_fit

    def coacd(self, b, mesh):
        wp = self.std["collision"]["works_pieces"]
        data = trimesh.exchange.stl.export_stl(mesh)
        key = hashlib.sha256(data + json.dumps(wp, sort_keys=True).encode()).hexdigest()
        work = os.path.join(self.out, ".work", b)
        if self.cache:
            cd = os.path.join(self.cache, key)
            if os.path.isfile(os.path.join(cd, "done")):
                return [G.load_mesh(os.path.join(cd, f)) for f in sorted(os.listdir(cd)) if f.endswith(".stl") and f != "src.stl"]
            work = cd
        os.makedirs(work, exist_ok=True)
        src = os.path.join(work, "src.stl")
        with open(src, "wb") as fh:
            fh.write(data)
        # the decomposition runs in the review's own process, under the review's one CPU and memory limit (the
        # works'); its bound is the count of triangles (solids.triangles), judged before any measuring starts
        from . import gateutil
        from . import coacd_run
        gateutil.at("decomposing body %s into convex pieces" % b)
        coacd_run.decompose_file(src, work, wp["threshold"], wp["max_convex_hull"], wp["seed"])
        hulls = [G.load_mesh(os.path.join(work, f)) for f in sorted(os.listdir(work)) if f.endswith(".stl") and f != "src.stl"]
        if self.cache:
            with open(os.path.join(work, "done"), "w") as fh:
                fh.write("ok\n")
        return hulls

    # ------------------------------------------------------------------ the kit
    def run(self):
        self.problems = []
        rel = dmod.load_release(self.rel_dir, self.cat, self.std)
        self.d = d = rel.design
        self.structure()
        early = self.structure_problems + self.check_excludes() + self.preflight()
        if early:
            raise dmod.ReleaseError(early)
        for sub in ("meshes/visual", "meshes/collision", "parts"):
            os.makedirs(os.path.join(self.out, sub), exist_ok=True)
        base = self.std["topology"]["base_unit"]
        bodies, measure = {}, {}
        world_meshes = {}          # body -> [meshes in R] (for parts/ and the checks)
        module_T = {}

        def mass_entry(M, com, Ic, o):
            if M <= 0 or not np.all(np.isfinite(com)) or not np.all(np.isfinite(Ic)):
                return {"mass_kg": 0.0, "com_m": [0.0, 0.0, 0.0], "inertia_diag": [1e-06] * 3, "inertia_quat": [1.0, 0.0, 0.0, 0.0]}
            w, q = G.principal(Ic)
            for i in range(3):
                # a closed solid's principal moments satisfy A + B >= C; an open shell's need not (it is refused by
                # solids.closed, and the kit's numbers stay physical)
                others = w[(i + 1) % 3] + w[(i + 2) % 3]
                if w[i] > others:
                    w[i] = others
            return {"mass_kg": round(float(M), 5), "com_m": _r(com - o, 6), "inertia_diag": _r(w, 9), "inertia_quat": _r(q, 8)}

        def write_visual(b, by_mat, o):
            vis = {}
            for mat in sorted(by_mat):
                mm = trimesh.util.concatenate(by_mat[mat]) if len(by_mat[mat]) > 1 else by_mat[mat][0].copy()
                mm.apply_translation(-o)
                rel_ = "meshes/visual/%s__%s.stl" % (b, mat)
                G.write_stl(mm, os.path.join(self.out, rel_))
                vis[mat] = rel_
            return vis

        order_bodies = list(d["bodies"]) + list(d["modules"]) + [m["output_body"] for m in d["modules"].values() if m.get("output_body")] + \
            list(d["end_effectors"]) + [e["drive_body"] for e in d["end_effectors"].values()]
        for b in order_bodies:
            o = self.origin(b)
            role = self.names[b]
            ent = {"unit": self.unit[b]}
            if self.arm[b] is not None:
                ent["side"] = self.arm[b]
            ent["link"] = self.link[b]
            ent["T_design_arm"] = _r(_T(o), 9)
            ent["role"] = role
            fixed_base = self.unit[b] == base and role != "module_output"
            if role == "structure":
                by_mat, items, meas = self.structural(b)
                measure[b] = {"role": role, "solids": meas}
                M, com, Ic = G.mass_properties(items)
                ent.update(mass_entry(0 if fixed_base else M, com, Ic, o))
                measure[b]["mass_kg_computed"] = float(M)
                ent["visual"] = write_visual(b, by_mat, o)
                kinds = {}
                for sd in d["bodies"][b]["solids"]:
                    kinds.setdefault(sd["material"], set()).add(sd.get("kind", "made"))
                hw_only = sorted(m_ for m_, k_ in kinds.items() if k_ == {"hardware"})
                if hw_only:
                    ent["hardware_only"] = hw_only
                solids = [m for ms in by_mat.values() for m in ms]
                world_meshes[b] = solids
                files, route, fit = self.pieces(b, solids, d["bodies"][b].get("collision"), None, None)
            elif role == "module_case":
                mesh, T, mod = self.module_mesh(b)
                module_T[b] = T
                Mk = float(mod["figures"]["mass_kg"])
                M, com, Ic = G.mass_properties([(mesh, None, Mk)])
                ent.update(mass_entry(0 if fixed_base else M, com, Ic, o))
                ent["visual"] = write_visual(b, {"dark": [mesh]}, o)
                world_meshes[b] = [mesh]
                measure[b] = {"role": role, "catalogue_id": d["modules"][b]["catalogue_id"], "mass_kg_computed": Mk}
                files, route, fit = self.pieces(b, [mesh], d["modules"][b].get("collision"), mod["geometry"]["case_collision"], T)
            elif role == "hand":
                hand, drive, T, ee = self.ee_meshes(b)
                hb = ee["bodies"]["hand"]
                R = T[:3, :3]
                com = T[:3, 3] + R @ np.asarray(hb["com_m"], float)
                Ic = self._rot_inertia(hb, R)
                ent.update(mass_entry(float(hb["mass_kg"]), com, Ic, o))
                ent["visual"] = write_visual(b, {k: [v] for k, v in hand.items()}, o)
                world_meshes[b] = list(hand.values())
                measure[b] = {"role": role, "catalogue_id": d["end_effectors"][b]["catalogue_id"], "mass_kg_computed": float(hb["mass_kg"])}
                given = (d["end_effectors"][b].get("collision") or {}).get("hand")
                files, route, fit = self.pieces(b, list(hand.values()), given, hb["collision"], T)
            elif role == "hand_drive":
                h = [x for x, e in d["end_effectors"].items() if e["drive_body"] == b][0]
                hand, drive, T, ee = self.ee_meshes(h)
                db = ee["bodies"]["drive"]
                R = T[:3, :3]
                com = T[:3, 3] + R @ (np.asarray(db["com_m"], float))
                Ic = self._rot_inertia(db, R)
                ent.update(mass_entry(float(db["mass_kg"]), com, Ic, o))
                ent["visual"] = write_visual(b, {k: [v] for k, v in drive.items()}, o)
                world_meshes[b] = list(drive.values())
                measure[b] = {"role": role, "catalogue_id": d["end_effectors"][h]["catalogue_id"], "mass_kg_computed": float(db["mass_kg"])}
                given = (d["end_effectors"][h].get("collision") or {}).get("drive")
                files, route, fit = self.pieces(b, list(drive.values()), given, db["collision"], T)
            else:   # module_output: the works' flange model
                c = [x for x, m in d["modules"].items() if m.get("output_body") == b][0]
                bodies[b] = self.rotor(b, c, o, ent)
                measure[b] = {"role": role}
                continue
            ent["collision"] = files
            measure[b]["pieces"] = {"route": route, "count": len(files), "designer_fit": fit}
            ent["parent"] = self.parent[b]
            ent["joint"] = self.body_joint(b, o)
            bodies[b] = ent
        # the parents and hinges of output bodies were set in rotor(); every other body: parent, joint
        for b, ent in bodies.items():
            ent.setdefault("parent", self.parent[b])
            ent.setdefault("joint", self.body_joint(b, self.origin(b)))
        self.bodies = bodies
        kit = self.assemble(bodies, module_T)
        # parts: each loose unit's true mesh in its root's frame
        for u in kit["loose"]:
            ms = []
            for b in self.units[u]:
                ms += [m.copy() for m in world_meshes.get(b, [])]
            if ms:
                um = trimesh.util.concatenate(ms)
                um.apply_translation(-self.origin(u))
                G.write_stl(um, os.path.join(self.out, "parts", "%s.stl" % u))
        with open(os.path.join(self.out, "kit.json"), "w") as f:
            json.dump(kit, f, indent=1)
        shutil.rmtree(os.path.join(self.out, ".work"), ignore_errors=True)
        return {"ok": not self.problems, "problems": list(self.problems), "measure": measure, "kit": kit, "kit_dir": self.out,
                "design_sha256": release_digest(self.rel_dir), "seconds": time.time() - self.t0,
                "world_meshes": world_meshes}

    def links_table(self, bodies):
        """{link: {"bodies": [...], "parent_joint": joint or null}}"""
        inv = {}
        for j, jj in self.d["joints"].items():
            inv[self.link[jj["bodies"][1]]] = j
        out = {}
        for b in bodies:
            l = self.link[b]
            out.setdefault(l, {"bodies": [], "parent_joint": inv.get(l)})["bodies"].append(b)
        return out

    def _rot_inertia(self, bd, R):
        q = np.asarray(bd["inertia_quat"], float)
        import mujoco
        Rq = np.zeros(9)
        mujoco.mju_quat2Mat(Rq, q)
        Rq = Rq.reshape(3, 3)
        I = Rq @ np.diag(bd["inertia_diag"]) @ Rq.T
        return R @ I @ R.T

    def body_joint(self, b, o):
        if b not in self.hinge:
            return None
        j, kind = self.hinge[b]
        if kind == "joint":
            jj = self.d["joints"][j]
            ax = np.asarray(jj["axis"], float)
            ax = ax / np.linalg.norm(ax)
            return {"name": j, "axis": _r(ax, 6), "range": [float(v) for v in jj["range"]], "anchor_arm": _r(jj["pivot"], 6)}
        br = self.d["bearings"][j]
        ax = np.asarray(br["axis"], float)
        ax = ax / np.linalg.norm(ax)
        return {"name": j, "axis": _r(ax, 6), "range": None, "anchor_arm": _r(br["pivot"], 6)}

    def rotor(self, b, c, o, ent):
        """the output flange body of module c (the works' disc model on the output face, along the joint axis)"""
        d = self.d
        m = d["modules"][c]
        jj = d["joints"][m["joint"]]
        mesh, T, mod = self.module_mesh(c)
        ax = np.asarray(jj["axis"], float)
        ax = ax / np.linalg.norm(ax)
        p0 = np.asarray(jj["pivot"], float)
        V = np.asarray(mesh.vertices, float)
        s_ = (V - p0) @ ax
        sign = 1.0 if float(np.dot(ax, T[:3, 2])) > 0 else -1.0
        face = float(np.max(sign * s_))
        radial = V - p0 - np.outer(s_, ax)
        D = 2.0 * float(np.percentile(np.linalg.norm(radial, axis=1), 99))
        rad, th = 0.36 * D, float(mod["geometry"]["output_disc_thickness_m"])
        n = sign * ax
        c_arm = p0 + ax * (sign * (face - th / 2 - 0.0003))
        f_arm = p0 + ax * (sign * face)
        ent.update({"parent": c, "rotor_of": m["catalogue_id"], "joint": self.body_joint(b, o),
                    "mass_kg": 0.02 if D > 0.08 else 0.01,
                    "disc": {"centre_m": _r(c_arm - o, 6), "normal": _r(n, 6), "radius_m": round(rad, 4), "thickness_m": th},
                    "face_m": _r(f_arm - o, 6), "mark_deg": 0.0, "motor_diameter_m": round(D, 4), "visual": {}, "collision": [],
                    "com_m": _r(c_arm - o, 6), "inertia_diag": list(ROTOR_INERTIA), "inertia_quat": [1, 0, 0, 0]})
        for mm in d["mates"]:
            if mm["kind"] == "flange" and mm["module"] == c:
                ent["mark_deg"] = float(mm.get("index_deg", 0.0))
        return ent

    def assemble(self, bodies, module_T):
        d, std = self.d, self.std
        base = std["topology"]["base_unit"]
        mates, loose = [], []
        fl, se = std["mates"]["flange"], std["mates"]["seat"]
        moved_unit_of = {}
        for mm in d["mates"]:
            a, b2 = self._mate_bodies(mm)
            ua, ub = self.unit[a], self.unit[b2]
            carrier, part = (a, b2) if self.depth.get(ua, 1e9) <= self.depth.get(ub, 1e9) else (b2, a)
            moved = self.unit[part]
            moved_unit_of[mm["id"]] = moved
            Tc, Tp = np.asarray(bodies[carrier]["T_design_arm"], float), np.asarray(bodies[part]["T_design_arm"], float)
            x = {"id": mm["id"]}
            side = bodies[part].get("side") or bodies[carrier].get("side")
            if side:
                x["side"] = side
            x.update({"kind": mm["kind"], "carrier": carrier, "part": part, "unit": moved})
            holds_module = any(self.names[bb] in ("module_case",) for bb in self.units[moved])
            if mm["kind"] == "flange":
                x["weight"] = fl["weight"]
            else:
                x["weight"] = se["weight_module"] if holds_module else se["weight_part"]
            req = []
            # a flange onto the output of a module that is its own loose unit needs that module's seat first
            if mm["kind"] == "flange":
                cu = self.unit[d["modules"][mm["module"]]["output_body"]]
                if cu != base and all(self.names[bb] in ("module_case", "module_output") for bb in self.units[cu]):
                    if cu in self.moved_by:
                        req.append(self.moved_by[cu])
            for r in mm.get("requires") or []:
                if r not in req:
                    req.append(r)
            x["requires"] = req
            x["exclude_pair"] = fl["exclude_pair"] if mm["kind"] == "flange" else se["exclude_pair"]
            tol = fl if mm["kind"] == "flange" else se
            x["tol_pos_mm"], x["tol_ang_deg"] = tol["tol_pos_mm"], tol["tol_ang_deg"]
            if mm["kind"] == "flange":
                x["axial_tol_mm"] = fl["axial_tol_mm"]
            x["T_part_in_carrier"] = _r(np.linalg.inv(Tc) @ Tp, 9)
            if mm["kind"] == "flange":
                rotor = d["modules"][mm["module"]]["output_body"]
                rbd = bodies[rotor]
                F = np.eye(4)
                z = np.asarray(rbd["disc"]["normal"], float)
                xx = dmod.ref_x(z)
                F[:3, :3] = np.column_stack([xx, np.cross(z, xx), z])
                F[:3, 3] = np.asarray(rbd["T_design_arm"], float)[:3, 3] + np.asarray(rbd["face_m"], float)
                x["frame_in_carrier"] = _r(np.linalg.inv(Tc) @ F, 9)
                x["frame_in_part"] = _r(np.linalg.inv(Tp) @ F, 9)
                x["rotor"] = rotor
                x["joint"] = rbd["joint"]["name"]
                x["bolt_pitch_deg"] = float(self.cat["joint_modules"][d["modules"][mm["module"]]["catalogue_id"]]["geometry"]["bolt_pitch_deg"])
                x["design_clock_deg"] = fl["design_clock_deg"]
            else:
                if mm.get("axis_joint"):
                    x["axis_joint"] = mm["axis_joint"]
                x["frame_in_carrier"] = np.eye(4).tolist()
                x["frame_in_part"] = _r(np.linalg.inv(Tp) @ Tc, 9)
            x["co_welds"] = [{"carrier": cw["carrier"], "part": cw["part"],
                              "T_part_in_carrier": _r(np.linalg.inv(np.asarray(bodies[cw["carrier"]]["T_design_arm"], float)) @
                                                      np.asarray(bodies[cw["part"]]["T_design_arm"], float), 9)}
                             for cw in mm.get("co_welds") or []]
            u = np.asarray(mm["insertion"], float)
            u = (u / np.linalg.norm(u)).tolist()
            x["insertion_arm"] = u
            x["insertion_in_carrier"] = u
            mates.append(x)
            if moved not in loose:
                loose.append(moved)
        for u in sorted(self.units):
            if u != base and u not in loose:
                loose.append(u)
        joints, hinge_tab = {}, {}
        for a, js in d["arms"].items():
            for j in js:
                jj = d["joints"][j]
                cid = d["modules"][jj["module"]]["catalogue_id"]
                nb = self.cat["joint_modules"][cid]["nominal_backdrive"]
                hg = {"frictionloss": nb["coulomb_friction_Nm"], "damping": nb["viscous_damping_Nm_s_per_rad"], "armature": nb["armature_kg_m2"]}
                hinge_tab[cid] = hg
                ax = np.asarray(jj["axis"], float)
                joints[j] = {"anchor_arm": _r(jj["pivot"], 6), "axis_arm": _r(ax / np.linalg.norm(ax), 6), "range": [float(v) for v in jj["range"]],
                             "motor": cid, "hinge": dict(hg), "side": a}
        bearings = {}
        for bn, br in (d.get("bearings") or {}).items():
            ax = np.asarray(br["axis"], float)
            bearings[bn] = {"anchor_arm": _r(br["pivot"], 6), "axis_arm": _r(ax / np.linalg.norm(ax), 6), "range": None,
                            "hinge": dict(BEARING_HINGE), "note": "a plate on a bearing of its unit"}
        joint_links = {j: list(d["joints"][j]["bodies"]) for a, js in d["arms"].items() for j in js}
        excl = []
        for bn, br in (d.get("bearings") or {}).items():
            if br.get("bearing_body"):
                excl.append([br["child"], br["bearing_body"]])
        for c, m in d["modules"].items():
            if m.get("output_body"):
                excl.append([m["output_body"], c])
        for pair in d.get("excludes") or []:
            if pair not in excl and pair[::-1] not in excl:
                excl.append(list(pair))
        units = {}
        for u in [base] + loose:
            bl = [b for b in bodies if self.unit[b] == u]
            units[u] = {"bodies": bl, "root": u, "free": u != base, "mass_kg": round(sum(bodies[b]["mass_kg"] for b in bl), 4)}
        # the base unit's lowest point in R: the cell's fixture height and the station's riser
        zlow = None
        for b in self.units.get(base, []):
            for f in bodies[b].get("visual", {}).values():
                mm = trimesh.load(os.path.join(self.out, f), force="mesh")
                z = float(mm.vertices[:, 2].min() + bodies[b]["T_design_arm"][2][3])
                zlow = z if zlow is None else min(zlow, z)
        zlow = 0.0 if zlow is None else zlow
        zcol = None
        for b in self.units.get(base, []):
            for f in bodies[b].get("collision") or []:
                mm = trimesh.load(os.path.join(self.out, f), force="mesh")
                z = float(mm.vertices[:, 2].min() + bodies[b]["T_design_arm"][2][3])
                zcol = z if zcol is None else min(zcol, z)
        zcol = zlow if zcol is None else zcol
        mount = {"xyz": [float(v) for v in d["mount"]["xyz"]], "yaw_deg": float(d["mount"]["yaw_deg"]),
                 "riser_m": float(d["mount"]["riser_m"])}
        # the base unit's footprint: its solids' points within 1 mm of its lowest face, as a rectangle in R
        fp = []
        for b in self.units.get(base, []):
            for f in bodies[b].get("visual", {}).values():
                mm = trimesh.load(os.path.join(self.out, f), force="mesh")
                V = np.asarray(mm.vertices) + np.asarray(bodies[b]["T_design_arm"], float)[:3, 3]
                fp.append(V[V[:, 2] <= zlow + 0.001])
        fp = np.vstack(fp) if fp else np.zeros((1, 3))
        base_footprint = {"x": [round(float(fp[:, 0].min()), 6), round(float(fp[:, 0].max()), 6)],
                          "y": [round(float(fp[:, 1].min()), 6), round(float(fp[:, 1].max()), 6)], "z": round(zlow, 6)}
        tools = {}
        for a in d["arms"]:
            h = d["tools"][a + "_tool"]["end_effector"]
            e = d["end_effectors"][h]
            ee = self.cat["end_effectors"][e["catalogue_id"]]
            T = dmod.module_T(e["pose"])
            o = self.origin(h)
            tf = ee["tool_frame"]
            tools[a + "_tool"] = {"arm": a, "body": h, "end_effector": e["catalogue_id"],
                                  "pos_m": _r(T[:3, 3] + T[:3, :3] @ np.asarray(tf["pos_m"], float) - o, 6),
                                  "z_axis": _r(T[:3, :3] @ np.asarray(tf["z_axis"], float), 6),
                                  "x_axis": _r(T[:3, :3] @ np.asarray(tf["x_axis"], float), 6)}
        modules = {}
        for c, m in d["modules"].items():
            modules[c] = {"catalogue_id": m["catalogue_id"], "joint": m["joint"], "case_body": c, "output_body": m.get("output_body"),
                          "T_module_arm": _r(module_T.get(c, dmod.module_T(m["pose"])), 9)}
        for h, e in d["end_effectors"].items():
            modules[h] = {"catalogue_id": e["catalogue_id"], "joint": None, "case_body": h, "output_body": None,
                          "drive_body": e["drive_body"], "T_module_arm": _r(dmod.module_T(e["pose"]), 9)}
        carve = {"pieces": {b: {"route": None} for b in bodies}}
        kit = {"kit_version": KIT_FORMAT, "arms": list(d["arms"]),
               "source": {"design_sha256": release_digest(self.rel_dir), "compiler": "mskit.compile 1",
                          "catalogue": "ms-catalogue/1", "standard_sha256": stdmod.digest()},
               "variant": {}, "units": units, "loose": loose, "bodies": bodies, "mates": mates, "order": [x["id"] for x in mates],
               "joints": joints, "bearings": bearings, "joint_links": joint_links, "hinge": hinge_tab, "extra_excludes": excl,
               "arm_mount": {"pedestal_top_m": round(-zlow - 0.001, 6), "frame_above_bench_m": round(-zcol, 6),
                             "note": "in the assembly cell's fixture the base unit's lowest collision point rests on the bench: the "
                                     "robot frame stands frame_above_bench_m above it"},
               "carve": carve, "modules": modules, "tools": tools, "park": {j: float(d["park"][j]) for j in joints},
               "mount": mount, "base_footprint": base_footprint, "links": self.links_table(bodies),
               "standard": {"format": std["format"], "sha256": stdmod.digest()},
               "chains": {a: list(js) for a, js in d["arms"].items()}}
        return kit


def compile_release(release_dir, out_dir, catalogue=None, standard=None, log=None, coacd_cache=None):
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    c = Compiler(release_dir, out_dir, catalogue, standard, log, coacd_cache)
    rep = c.run()
    # the pieces' routes into the kit's carve record (rewritten with them)
    kit = rep["kit"]
    for b, m in rep["measure"].items():
        if "pieces" in m:
            kit["carve"]["pieces"][b] = {"route": m["pieces"]["route"], "count": m["pieces"]["count"]}
        else:
            kit["carve"]["pieces"][b] = {"route": None, "count": 0}
    with open(os.path.join(out_dir, "kit.json"), "w") as f:
        json.dump(kit, f, indent=1)
    with open(os.path.join(out_dir, "links.json"), "w") as f:
        json.dump({"format": "ms-links/1", "links": kit["links"]}, f, indent=1)
    # the compiled kit's size against the standard's cap (the works deliver it to the engineer)
    n, size, why = kit_size_problem(out_dir, c.std["kit_files"])
    rep["kit_files"], rep["kit_bytes"] = n, size
    if why:
        rep["problems"].append(why)
    return rep


def kit_size_problem(kit_dir, kf):
    """(files, bytes, the refusal's text or None) of a compiled kit folder against the standard's caps on the kit's
    files and bytes"""
    n, size = 0, 0
    for root, _d, files in os.walk(kit_dir):
        for fn in files:
            n += 1
            size += os.path.getsize(os.path.join(root, fn))
    if n > kf["max_files"] or size > kf["max_bytes"]:
        return n, size, ("kit.files: the compiled kit would hold %d files and %d bytes (caps %d files, %d bytes): fewer "
                         "or larger collision pieces, or fewer bodies" % (n, size, kf["max_files"], kf["max_bytes"]))
    return n, size, None


def main(argv):
    rep = compile_release(argv[1], argv[2], coacd_cache=(argv[3] if len(argv) > 3 else None))
    out = {k: v for k, v in rep.items() if k not in ("kit", "world_meshes")}
    json.dump(out, sys.stdout, indent=1, default=float)
    sys.stdout.write("\n")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
