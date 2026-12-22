"""The structural check of the build standard: bending stress in every structural link and the tool's deflection.

For each arm and each joint k, the load path of the link it moves runs from joint k's pivot to the next joint's
pivot (the last link: to the tool point). At stations along that segment the works cut the link's made structural
solids (not the bought modules, not hardware) with the plane normal to the segment and compute the section's area
moments (from the solids filled as voxels of the standard's section pitch: the cells within half a pitch of the
plane). At each station:

  loads    everything outboard of the station (the rest of the arm at its computed masses, at the design zero) and
           either the rated payload at the tool point (all of it along one of +-x, +-y, +-z of R, any orientation of
           the arm) or the rated push at the tool point along one of the six directions, with the outboard weight
  stress   the largest bending stress over the section's boundary points; it must stay below the material's yield
           divided by the standard's safety factor
  tool     the tool point's static deflection under the rated payload (unit-load method over the stations, spans
           without structural material taken rigid), worst of the six directions; it must stay below the limit

    report = check(kit, std, urs) -> {"links": [...], "worst_utilisation", "tool_deflection_m", ...}

Below the stations, the measurements of four rules that read a kit's solids as material (the design review judges
them in checks02): one piece (each mesh filled on its own, `fill_each`; `pieces`), contact by surface samples
(`contact`: a module's case on its link's made solids, a seated unit on its carrier's unit) and the narrowest section of
a link's material between the two catalogue bodies that carry its load (`necks`: a minimum cut of the material's cells
and the stations' loads at it).
"""
import math
import os

import numpy as np
import trimesh

G = 9.81


def _basis(t):
    t = np.asarray(t, float) / np.linalg.norm(t)
    a = np.array([1.0, 0, 0]) if abs(t[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(t, a)
    u /= np.linalg.norm(u)
    return u, np.cross(t, u)


class Voxels(object):
    """a solid as filled voxels (cell centres in R) of the standard's section pitch; the surface's cells are the mesh
    library's voxeliser's with up to geometry.VOXEL_SUBDIVISION_STEPS rounds of edge bisection, made on chunks of
    faces (geometry.surface_voxel_grid), then filled; the cells of a sealed cavity are taken out by the inside test
    with one fixed second look (geometry.points_inside)"""

    def __init__(self, mesh, pitch):
        from . import geometry as G
        vg = G.surface_voxel_grid(mesh, pitch).fill()
        self.pitch = pitch
        pts = np.asarray(vg.points, float)
        cav = G.cavities(mesh)
        if cav and len(pts):
            keep = np.ones(len(pts), bool)
            for c in cav:
                lo, hi = c.bounds
                near = np.all((pts >= lo - pitch) & (pts <= hi + pitch), axis=1)
                if np.any(near):
                    idx = np.where(near)[0]
                    keep[idx[G.points_inside(c, pts[idx])]] = False
            pts = pts[keep]
        self.pts = pts


def section(vox, origin, t):
    """the cut of the voxelised solid by the plane through `origin` normal to t (the cells within half a pitch of
    the plane, each an area of pitch^2): area, centroid, second moments about the centroid in plane coordinates
    (u, v) and the cells' plane coordinates; None when the plane meets no material"""
    t = np.asarray(t, float) / np.linalg.norm(t)
    u, v = _basis(t)
    d = (vox.pts - origin) @ t
    sel = vox.pts[np.abs(d) <= 0.5 * vox.pitch]
    if len(sel) < 3:
        return None
    a = vox.pitch ** 2
    q = np.column_stack([(sel - origin) @ u, (sel - origin) @ v])
    c = q.mean(0)
    q = q - c
    A = a * len(q)
    Ixx = a * float(np.sum(q[:, 1] ** 2)) + A * a / 12.0
    Iyy = a * float(np.sum(q[:, 0] ** 2)) + A * a / 12.0
    Ixy = a * float(np.sum(q[:, 0] * q[:, 1]))
    return {"A": A, "c": tuple(c), "Ixx": Ixx, "Iyy": Iyy, "Ixy": Ixy, "pts": q, "u": u, "v": v}


def bending_stress(sec, Mu, Mv):
    """the largest |sigma| over the section's boundary for a bending moment (Mu about u, Mv about v)"""
    Ixx, Iyy, Ixy = sec["Ixx"], sec["Iyy"], sec["Ixy"]
    det = Ixx * Iyy - Ixy * Ixy
    if det <= 0:
        return float("inf")
    x, y = sec["pts"][:, 0], sec["pts"][:, 1]
    # generalised flexure: sigma = ((Mu Iyy + Mv Ixy) y - (Mv Ixx + Mu Ixy) x) / det, with Mu about the u axis
    s = ((Mu * Iyy + Mv * Ixy) * y - (Mv * Ixx + Mu * Ixy) * x) / det
    return float(np.max(np.abs(s)))


def check(kit, std, urs, stations=5):
    st = std["structure"]
    mats = std["materials"]
    bodies = kit["bodies"]
    link = {b: bb.get("link") or b for b, bb in bodies.items()}
    meshes = {}

    def made_mesh(lk):
        """the link's made structural solids (visual meshes of structure bodies, in R), material of the weakest"""
        if lk in meshes:
            return meshes[lk]
        ms, worst = [], None
        for b, bb in bodies.items():
            if link[b] != lk or bb.get("role") != "structure":
                continue
            o = np.asarray(bb["T_design_arm"], float)[:3, 3]
            for mat, f in bb.get("visual", {}).items():
                if mat in (bb.get("hardware_only") or []):
                    continue
                m = trimesh.load(os.path.join(kit["dir"], f), force="mesh")
                m.apply_translation(o)
                ms.append(m)
                y = mats[mat]["yield_Pa"]
                if worst is None or y / st["safety_factor"] < mats[worst]["yield_Pa"] / st["safety_factor"]:
                    worst = mat
        if ms:
            m = trimesh.util.concatenate(ms)
            pitch = max(st["section_pitch_m"], float(np.max(m.extents)) / st["max_cells"])
            meshes[lk] = (Voxels(m, pitch), worst)
        else:
            meshes[lk] = (None, worst)
        return meshes[lk]

    pay = float(urs["duty"]["payload_kg"]) * G
    push = float(urs["duty"]["push_N"])
    dirs = [np.array(v, float) for v in ([1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1])]
    rows, worst_u, defl = [], 0.0, {}
    for arm, js in kit["chains"].items():
        t = kit["tools"][arm + "_tool"]
        T = np.asarray(bodies[t["body"]]["T_design_arm"], float)[:3, 3] + np.asarray(t["pos_m"], float)
        dl = [link[kit["joint_links"][j][1]] for j in js]
        masses = []       # (link index, mass, centre)
        for b, bb in bodies.items():
            if bb.get("mass_kg", 0) > 0 and link[b] in dl:
                masses.append((dl.index(link[b]), float(bb["mass_kg"]), np.asarray(bb["T_design_arm"], float)[:3, 3] + np.asarray(bb["com_m"], float)))
        dsum = {i: 0.0 for i in range(len(dirs))}
        for k, j in enumerate(js):
            a = np.asarray(kit["joints"][j]["anchor_arm"], float)
            b_ = np.asarray(kit["joints"][js[k + 1]]["anchor_arm"], float) if k + 1 < len(js) else T
            L = float(np.linalg.norm(b_ - a))
            mesh, mat = made_mesh(dl[k])
            if L < 0.02 or mesh is None:
                rows.append({"arm": arm, "joint": j, "link": dl[k], "length_m": round(L, 4), "skipped": "no span" if L < 0.02 else "no made structure"})
                continue
            tdir = (b_ - a) / L
            allow = mats[mat]["yield_Pa"] / st["safety_factor"]
            E = mats[mat]["E_Pa"]
            best = None
            ds = L / stations
            for i in range(stations):
                x = a + tdir * (L * (0.1 + 0.8 * (i + 0.5) / stations))
                sec = section(mesh, x, tdir)
                if sec is None:
                    continue
                out = [(m, c) for (kk, m, c) in masses if kk > k or (kk == k and np.dot(c - x, tdir) > 0)]
                worst_s = 0.0
                for case in ("payload", "push"):
                    for di, d in enumerate(dirs):
                        M = np.zeros(3)
                        for m, c in out:
                            M += np.cross(c - x, m * G * d)
                        if case == "payload":
                            M += np.cross(T - x, pay * d)
                        else:
                            M += np.cross(T - x, push * d)
                        Mb = M - np.dot(M, tdir) * tdir
                        s = bending_stress(sec, float(Mb @ sec["u"]), float(Mb @ sec["v"]))
                        worst_s = max(worst_s, s)
                        if case == "payload":
                            Mp = np.cross(T - x, pay * d)
                            Mp = Mp - np.dot(Mp, tdir) * tdir
                            mu, mv = float(Mp @ sec["u"]), float(Mp @ sec["v"])
                            # unit-load deflection: the bending energy of the payload's moment per unit load
                            Imin = 0.5 * (sec["Ixx"] + sec["Iyy"]) - math.sqrt(0.25 * (sec["Ixx"] - sec["Iyy"]) ** 2 + sec["Ixy"] ** 2)
                            dsum[di] += (mu * mu + mv * mv) / (pay * E * max(Imin, 1e-18)) * ds
                util = worst_s / allow
                if best is None or util > best["utilisation"]:
                    best = {"station_m": np.round(x, 4).tolist(), "stress_MPa": round(worst_s / 1e6, 3), "allowed_MPa": round(allow / 1e6, 2),
                            "utilisation": round(util, 4), "area_mm2": round(sec["A"] * 1e6, 1), "material": mat}
            row = {"arm": arm, "joint": j, "link": dl[k], "length_m": round(L, 4)}
            if best is None:
                row["skipped"] = "no section of made structure on the path"
            else:
                row.update(best)
                worst_u = max(worst_u, best["utilisation"])
            rows.append(row)
        defl[arm] = max(dsum.values())
    return {"links": rows, "worst_utilisation": worst_u, "tool_deflection_m": defl}


# ------------------------------------------------------------------ one piece, contact, the narrowest section
# The four rules of the design review that read a compiled kit's solids as material: one piece (solids.one_piece), a
# joint module is mounted (structure.module_mount), a seat touches (mates.seat_contact) and the narrowest section on a
# link's load path (structure.neck). Every number is the standard's; nothing here depends on a thread count, on the
# order of a dictionary or on the clock.


def body_meshes(kit, b, skip=()):
    """the body's visual meshes at the design zero, in R: [(material, mesh)] in the order of the material names (the
    materials in `skip` left out; a mesh without faces is no solid)"""
    bb = kit["bodies"][b]
    o = np.asarray(bb["T_design_arm"], float)[:3, 3]
    vis = bb.get("visual") or {}
    out = []
    for mat in sorted(vis):
        if mat in skip:
            continue
        m = trimesh.load(os.path.join(kit["dir"], vis[mat]), force="mesh")
        if not len(m.faces):
            continue
        m.apply_translation(o)
        out.append((mat, m))
    return out


def fill_each(mesh, pitch):
    """one mesh filled ON ITS OWN as voxels of `pitch`: the mesh library's voxeliser with up to
    geometry.VOXEL_SUBDIVISION_STEPS rounds of edge bisection (24), made on chunks of faces
    (geometry.surface_voxel_grid), the enclosed space filled, a sealed cavity not taken out; the cells as integer
    indices of the grid of whole multiples of the pitch in R (n x 3)"""
    from . import geometry as G
    p = np.asarray(G.surface_voxel_grid(mesh, pitch).fill().points, float)
    if not len(p):
        return np.zeros((0, 3), np.int64)
    return np.round(p / pitch).astype(np.int64)


class Cells(object):
    """the meshes of a kit's bodies and their cells filled each on its own (fill_each), kept for one review: a body's
    meshes once, and the cells of one mesh at one pitch once (the same mesh at the same pitch gives the same cells)"""

    def __init__(self, kit):
        self.kit = kit
        self._meshes = {}
        self._cells = {}

    def meshes(self, b):
        if b not in self._meshes:
            self._meshes[b] = body_meshes(self.kit, b)
        return self._meshes[b]

    def made(self, b):
        """the body's meshes without its hardware materials"""
        hw = set(self.kit["bodies"][b].get("hardware_only") or [])
        return [(mat, m) for mat, m in self.meshes(b) if mat not in hw]

    def cells(self, b, mat, mesh, pitch):
        key = (b, mat, repr(float(pitch)))
        if key not in self._cells:
            self._cells[key] = fill_each(mesh, pitch)
        return self._cells[key]

    def drop_cells(self):
        self._cells = {}


def group_pitch(meshes, std):
    """the pitch of a group of meshes: the section pitch, or 1/max_cells of the group's largest extent when coarser"""
    st = std["structure"]
    lo = np.min([m.bounds[0] for m in meshes], axis=0)
    hi = np.max([m.bounds[1] for m in meshes], axis=0)
    return max(float(st["section_pitch_m"]), float(np.max(hi - lo)) / float(st["max_cells"]))


def pieces(cell_arrays, pitch):
    """the cells of several meshes on one grid, split into pieces of cells that share a face, an edge or a corner (no
    gap closed): {"cells", "pieces", "largest_share", "shares" (the four largest), "next_at_m" (the centre of the
    second largest piece in R, when there is one)}"""
    from scipy import ndimage
    cs = [c for c in cell_arrays if len(c)]
    if not cs:
        return None
    lo = np.min([c.min(0) for c in cs], axis=0) - 1
    hi = np.max([c.max(0) for c in cs], axis=0) + 1
    g = np.zeros(tuple(int(x) for x in (hi - lo + 1)), bool)
    for c in cs:
        i = c - lo
        g[i[:, 0], i[:, 1], i[:, 2]] = True
    lab, _n = ndimage.label(g, structure=np.ones((3, 3, 3), bool))
    sz = np.bincount(lab.ravel())[1:]
    total = int(g.sum())
    order = np.argsort(-sz, kind="stable")
    order = order[sz[order] > 0]
    out = {"cells": total, "pieces": int(len(order)), "largest_share": float(sz[order[0]]) / float(total),
           "shares": [float(sz[i]) / float(total) for i in order[:4]]}
    if len(order) > 1:
        idx = np.argwhere(lab == order[1] + 1)
        out["next_at_m"] = ((idx.mean(0) + lo) * pitch).tolist()
    return out


def surface_samples(meshes, n, per_mesh_min, seed):
    """points spread evenly by area over a part of several meshes: each mesh max(per_mesh_min, n x its area / the
    part's area) points (the plain sampler when the even one returns fewer than half), one fixed seed; each point
    stands for its own mesh's area divided by that mesh's points: [(points, area a point)]"""
    areas = [float(m.area) for m in meshes]
    total = float(sum(areas))
    out = []
    for m, a in zip(meshes, areas):
        k = max(int(per_mesh_min), int(round(n * a / total))) if total > 0 else int(per_mesh_min)
        p, _ = trimesh.sample.sample_surface_even(m, k, seed=seed)
        if len(p) < k // 2:
            p, _ = trimesh.sample.sample_surface(m, k, seed=seed)
        out.append((np.asarray(p, float), a / max(1, len(p))))
    return out


def contact(part_meshes, other_meshes, band, reach, n, per_mesh_min, seed):
    """the part's sampled surface against other solids: {"area_m2": the area of the points that lie inside one of the
    others or within `band` of its surface, "gap_m": the smallest distance of a point to the others when it is at
    most `reach`, else None, "points"}; the signed distance's sign off the surface comes from the inside test, made
    with one fixed second look (geometry.fixed_second_look)"""
    from . import geometry as G
    pts = surface_samples(part_meshes, n, per_mesh_min, seed)
    best = [np.full(len(p), -np.inf) for p, _w in pts]          # signed distance, positive inside
    margin = max(float(band), float(reach))
    for o in other_meshes:
        q = trimesh.proximity.ProximityQuery(o)
        lo, hi = o.bounds[0] - margin, o.bounds[1] + margin
        for i, (p, _w) in enumerate(pts):
            near = np.all((p >= lo) & (p <= hi), axis=1)
            if not np.any(near):
                continue
            with G.fixed_second_look():
                sd = np.asarray(q.signed_distance(p[near]), float)
            best[i][near] = np.maximum(best[i][near], sd)
    area = 0.0
    for (p, w), b in zip(pts, best):
        area += w * float(np.count_nonzero(b >= -band))
    gaps = [float(np.min(-b)) for b in best if len(b)]
    gap = min(gaps) if gaps else float("inf")
    gap = max(0.0, gap) if np.isfinite(gap) and gap <= reach else None
    return {"area_m2": area, "gap_m": gap, "points": int(sum(len(p) for p, _w in pts))}


def _material_grid(vox_pts, pitch):
    """the material's cells (a Voxels' centres) on a grid with three empty cells on every side: (bool grid, the
    grid's first cell as an integer index of the multiples of the pitch in R)"""
    idx = np.round(np.asarray(vox_pts, float) / pitch).astype(np.int64)
    ilo = idx.min(0) - 3
    shape = tuple(int(x) for x in (idx.max(0) - ilo + 4))
    g = np.zeros(shape, bool)
    i = idx - ilo
    g[i[:, 0], i[:, 1], i[:, 2]] = True
    return g, ilo


def _on_grid(cell_arrays, ilo, shape):
    g = np.zeros(shape, bool)
    for c in cell_arrays:
        if not len(c):
            continue
        i = c - ilo
        ok = np.all((i >= 0) & (i < np.asarray(shape)), axis=1)
        i = i[ok]
        g[i[:, 0], i[:, 1], i[:, 2]] = True
    return g


def min_cut(grid, S, T):
    """the minimum cut of the material's graph between the cells S and the cells T (one node a cell; cells that share
    a face joined both ways with capacity 1; S joined to the source and T to the sink without a bound): (the flow's
    value, the cut's faces as pairs of cell indices (n x 2 x 3), each face's axis) with the cut taken nearest S: the
    faces between the cells the source still reaches in the residual graph and the rest"""
    from scipy import sparse
    from scipy.sparse.csgraph import breadth_first_order, maximum_flow
    idx = np.argwhere(grid)
    n = len(idx)
    ident = -np.ones(grid.shape, np.int64)
    ident[idx[:, 0], idx[:, 1], idx[:, 2]] = np.arange(n)
    us, vs, axs = [], [], []
    for ax in range(3):
        a = [slice(None)] * 3
        b = [slice(None)] * 3
        a[ax] = slice(0, -1)
        b[ax] = slice(1, None)
        ia, ib = ident[tuple(a)], ident[tuple(b)]
        ok = (ia >= 0) & (ib >= 0)
        us.append(ia[ok])
        vs.append(ib[ok])
        axs.append(np.full(int(ok.sum()), ax))
    del ident
    u, v, axis = np.concatenate(us), np.concatenate(vs), np.concatenate(axs)
    big = 10 ** 7
    s_node, t_node = n, n + 1
    flat = np.ravel_multi_index(tuple(idx.T), grid.shape)
    si = np.flatnonzero(S.ravel()[flat])
    ti = np.flatnonzero(T.ravel()[flat])
    rows = np.concatenate([u, v, np.full(len(si), s_node), ti]).astype(np.int32)
    cols = np.concatenate([v, u, si, np.full(len(ti), t_node)]).astype(np.int32)
    caps = np.concatenate([np.ones(len(u) * 2, np.int32), np.full(len(si) + len(ti), big, np.int32)])
    cap = sparse.csr_matrix((caps, (rows, cols)), shape=(n + 2, n + 2), dtype=np.int32)
    del rows, cols, caps
    res = maximum_flow(cap, s_node, t_node)
    resid = (cap - res.flow).tocsr()
    resid.data = np.maximum(resid.data, 0)
    resid.eliminate_zeros()
    reach = np.zeros(n + 2, bool)
    reach[breadth_first_order(resid, s_node, directed=True, return_predecessors=False)] = True
    cut = reach[u] != reach[v]
    faces = np.stack([idx[u[cut]], idx[v[cut]]], axis=1)
    return int(res.flow_value), faces, axis[cut]


def cut_section(centres, axes, pitch):
    """the cut's faces as a section: the plane through the faces' centres normal to their least-variance direction
    (the commonest face axis when there are fewer than three faces, or when the faces' own normals lie on average
    less than 0.3 along it); each face counts pitch^2 times the cosine between its normal and the plane's; centroid
    and second moments in the plane, each face's own term added"""
    c = centres.mean(0)
    common = np.eye(3)[int(np.bincount(axes, minlength=3).argmax())]
    if len(centres) >= 3:
        _w, V = np.linalg.eigh(np.cov((centres - c).T))
        nrm = V[:, 0]
    else:
        nrm = common
    fa = np.eye(3)[axes]
    if float(np.abs(fa @ nrm).mean()) < 0.3:
        nrm = common
    nrm = nrm / np.linalg.norm(nrm)
    w = pitch ** 2 * np.abs(fa @ nrm)
    u, v = _basis(nrm)
    q = np.column_stack([(centres - c) @ u, (centres - c) @ v])
    A = float(w.sum())
    if A <= 0:
        return None
    qc = (q * w[:, None]).sum(0) / A
    q = q - qc
    a = pitch ** 2
    return {"A": A, "Ixx": float(np.sum(w * q[:, 1] ** 2)) + A * a / 12.0, "Iyy": float(np.sum(w * q[:, 0] ** 2)) + A * a / 12.0,
            "Ixy": float(np.sum(w * q[:, 0] * q[:, 1])), "pts": q, "u": u, "v": v, "n": nrm, "centre": c + qc[0] * u + qc[1] * v}


def layer_section(centres, pitch, direction):
    """one layer of cells as the section (each cell one face of pitch^2): the plane normal to the cells' least-variance
    direction when there are at least three cells and that variance is under a quarter of the next one, else normal
    to `direction`"""
    c = centres.mean(0)
    d = np.asarray(direction, float)
    nrm = d / np.linalg.norm(d) if np.linalg.norm(d) > 0 else np.array([0.0, 0.0, 1.0])
    if len(centres) >= 3:
        w_, V = np.linalg.eigh(np.cov((centres - c).T))
        if w_[1] > 1e-12 and w_[0] < 0.25 * w_[1]:
            nrm = V[:, 0]
    u, v = _basis(nrm)
    q = np.column_stack([(centres - c) @ u, (centres - c) @ v])
    a = pitch ** 2
    A = a * len(q)
    return {"A": A, "Ixx": a * float(np.sum(q[:, 1] ** 2)) + A * a / 12.0, "Iyy": a * float(np.sum(q[:, 0] ** 2)) + A * a / 12.0,
            "Ixy": a * float(np.sum(q[:, 0] * q[:, 1])), "pts": q, "u": u, "v": v, "n": nrm, "centre": c}


def corner_stress(sec, Mu, Mv, pitch):
    """the stations' flexure formula, the largest |sigma| over the faces taken half a cell beyond their centres"""
    Ixx, Iyy, Ixy = sec["Ixx"], sec["Iyy"], sec["Ixy"]
    det = Ixx * Iyy - Ixy * Ixy
    if det <= 0:
        return float("inf")
    x, y = sec["pts"][:, 0], sec["pts"][:, 1]
    ky = (Mu * Iyy + Mv * Ixy) / det
    kx = (Mv * Ixx + Mu * Ixy) / det
    h = 0.5 * pitch
    return float(np.max(np.abs(ky * y - kx * x) + abs(ky) * h + abs(kx) * h))


def _disc_cells(bb, pitch):
    """a module output's disc (centre: the body's origin plus face_m; disc.normal; disc.radius_m) as a plate two cells
    thick centred on the face, filled as a mesh on its own"""
    f = np.asarray(bb["T_design_arm"], float)[:3, 3] + np.asarray(bb["face_m"], float)
    Td = trimesh.geometry.align_vectors([0.0, 0.0, 1.0], np.asarray(bb["disc"]["normal"], float))
    Td[:3, 3] = f
    return fill_each(trimesh.creation.cylinder(radius=float(bb["disc"]["radius_m"]), height=2 * pitch, sections=96, transform=Td), pitch)


def neck_bodies(kit, arm, js, k, lk):
    """the catalogue bodies that bring the load into the link lk moved by joint js[k] and take it out: of joint k's
    module and of joint k+1's module the body on this link (a joint that no module names, or whose module has no body
    on the link, gives none); on the chain's last link the end effector (the kit's tool body): [(body, what)]"""
    bodies = kit["bodies"]
    link = {b: bb.get("link") or b for b, bb in bodies.items()}
    mod_of = {}
    for name in sorted(kit["modules"]):
        mod = kit["modules"][name]
        if mod.get("joint") and mod["joint"] not in mod_of:
            mod_of[mod["joint"]] = mod
    out = []
    for jj in [js[k]] + ([js[k + 1]] if k + 1 < len(js) else []):
        mod = mod_of.get(jj)
        if mod is None:
            continue
        for key, what in (("case_body", "case"), ("output_body", "output")):
            b = mod.get(key)
            if b and b in bodies and link[b] == lk:
                out.append((b, "%s of %s" % (what, jj)))
    if k + 1 >= len(js):
        t = (kit.get("tools") or {}).get("%s_tool" % arm)
        if t and t.get("body") in bodies:
            out.append((t["body"], "end effector"))
    return out


def bolted_to_each_other(kit, a, b):
    """the id of a flange mate that bolts the two bodies to each other (its rotor the one, the body bolted on it the
    other), else None"""
    for m in kit["mates"]:
        if m.get("kind") == "flange" and m.get("rotor"):
            other = m["part"] if m["carrier"] == m["rotor"] else m["carrier"]
            if {m["rotor"], other} == {a, b}:
                return m["id"]
    return None


def neck_material(meshes, std):
    """a link's material for its narrowest section: its structure meshes (made and hardware) taken as ONE mesh and
    filled as the stations fill a link (Voxels: sealed cavities left out) at max(the section pitch, the mesh's
    largest extent / max_cells); when that gives more cells than the standard's cap the grid is coarsened by whole
    multiples of that pitch until it has no more: (Voxels, pitch, the multiple, the cells at the first pitch)"""
    st = std["structure"]
    cap = int(st["neck"]["max_material_cells"])
    M = trimesh.util.concatenate(meshes)
    p0 = max(float(st["section_pitch_m"]), float(np.max(M.extents)) / float(st["max_cells"]))
    vox = Voxels(M, p0)
    first = len(vox.pts)
    mult = 1
    while len(vox.pts) > cap:
        mult += 1
        vox = Voxels(M, p0 * mult)
    return vox, p0 * mult, mult, first


def necks(kit, std, urs, cells):
    """the narrowest section of every link a joint moves that has a made structural solid: one row a joint with
    "ok" and "case" (measured, layer, fewer_bodies, too_many_bodies, bolted, no_patch, not_joined, unmeasured) and
    the figures"""
    mats = std["materials"]
    bodies = kit["bodies"]
    link = {b: bb.get("link") or b for b, bb in bodies.items()}
    rows = []
    for arm in sorted(kit["chains"]):
        js = list(kit["chains"][arm])
        t = kit["tools"][arm + "_tool"]
        Tp = np.asarray(bodies[t["body"]]["T_design_arm"], float)[:3, 3] + np.asarray(t["pos_m"], float)
        dl = [link[kit["joint_links"][j][1]] for j in js]
        masses = []
        for b in sorted(bodies):
            bb = bodies[b]
            if bb.get("mass_kg", 0) > 0 and link[b] in dl:
                masses.append((dl.index(link[b]), float(bb["mass_kg"]), np.asarray(bb["T_design_arm"], float)[:3, 3] + np.asarray(bb["com_m"], float)))
        for k, j in enumerate(js):
            lk = dl[k]
            mesh_list, worst = [], None
            for b in sorted(bodies):
                bb = bodies[b]
                if link[b] != lk or bb.get("role") != "structure":
                    continue
                hw = set(bb.get("hardware_only") or [])
                for mat, m in cells.meshes(b):
                    mesh_list.append(m)
                    if mat not in hw and (worst is None or mats[mat]["yield_Pa"] < mats[worst]["yield_Pa"]):
                        worst = mat
            if worst is None:
                continue                      # no made structural solid: no item
            row = {"arm": arm, "joint": j, "link": lk}
            names = neck_bodies(kit, arm, js, k, lk)
            row["bodies"] = [list(x) for x in names]
            if len(names) < 2:
                row.update({"ok": True, "case": "fewer_bodies"})
                rows.append(row)
                continue
            if len(names) > 2:
                row.update({"ok": False, "case": "too_many_bodies"})
                rows.append(row)
                continue
            mate = bolted_to_each_other(kit, names[0][0], names[1][0])
            if mate:
                row.update({"ok": True, "case": "bolted", "mate": mate})
                rows.append(row)
                continue
            try:
                _neck_measure(row, names, mesh_list, worst, masses, k, Tp, std, urs, cells, bodies)
            except MemoryError:
                raise
            except Exception as e:  # noqa: BLE001 - a measurement that did not complete fails its item
                row.update({"ok": False, "case": "unmeasured", "why": "%s: %s" % (type(e).__name__, str(e).replace("\n", " ")[:200])})
            rows.append(row)
    return rows


def _neck_measure(row, names, mesh_list, worst, masses, k, Tp, std, urs, cells, bodies):
    """the measured part of a row of `necks` (the material, the patches, the cut, the section, the loads), into row"""
    from scipy import ndimage
    st = std["structure"]
    mats = std["materials"]
    pay = float(urs["duty"]["payload_kg"]) * G
    push = float(urs["duty"]["push_N"])
    dirs = [np.array(v, float) for v in ([1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1])]
    box = np.ones((3, 3, 3), bool)
    vox, pitch, mult, first = neck_material(mesh_list, std)
    grid, ilo = _material_grid(vox.pts, pitch)
    del vox
    row.update({"pitch_m": pitch, "coarsened": mult, "cells_at_first_pitch": first, "material_cells": int(grid.sum())})
    patches = []
    for b, _what in names:
        bb = bodies[b]
        if bb.get("role") == "module_output":
            cl = [_disc_cells(bb, pitch)]
        else:
            cl = [cells.cells(b, mat, m, pitch) for mat, m in cells.meshes(b)]
        ag = _on_grid(cl, ilo, grid.shape)
        patches.append(ndimage.binary_dilation(ag, structure=box, iterations=1) & grid)
    row["patch_cells"] = [int(p.sum()) for p in patches]
    empty = [names[i][0] for i in range(2) if not patches[i].any()]
    if empty:
        row.update({"ok": False, "case": "no_patch", "empty": empty})
        return
    S, T = patches
    cS = (np.argwhere(S).mean(0) + ilo) * pitch
    cT = (np.argwhere(T).mean(0) + ilo) * pitch
    shared = S & T
    row["shared_cells"] = int(shared.sum())
    if shared.any():
        S, T = S & ~shared, T & ~shared
    if S.any() and T.any():
        flow, faces, axes = min_cut(grid, S, T)
        row["neck_area_m2"] = flow * pitch ** 2
        if flow <= 0:
            row.update({"ok": False, "case": "not_joined"})
            return
        centres = (0.5 * faces.sum(1) + ilo) * pitch
        sec = cut_section(centres, axes, pitch)
        row["case"] = "measured"
    else:
        centres = (np.argwhere(shared) + ilo) * pitch
        row["neck_area_m2"] = len(centres) * pitch ** 2
        sec = layer_section(centres, pitch, cT - cS)
        row["case"] = "layer"
    if sec is None:
        row.update({"ok": False, "case": "not_joined"})
        return
    x = sec["centre"]
    sgn = 1.0 if float(sec["n"] @ (cT - cS)) >= 0 else -1.0
    out = [(m, c) for (kk, m, c) in masses if kk > k or (kk == k and sgn * float(np.dot(c - x, sec["n"])) > 0)]
    worst_s = 0.0
    for load in (pay, push):
        for d in dirs:
            Mo = np.zeros(3)
            for m, c in out:
                Mo += np.cross(c - x, m * G * d)
            Mo += np.cross(Tp - x, load * d)
            Mb = Mo - np.dot(Mo, sec["n"]) * sec["n"]
            worst_s = max(worst_s, corner_stress(sec, float(Mb @ sec["u"]), float(Mb @ sec["v"]), pitch))
    allow = mats[worst]["yield_Pa"] / st["safety_factor"]
    row.update({"section_area_m2": sec["A"], "at_m": [float(v) for v in x], "normal": [float(v) for v in sgn * sec["n"]],
                "stress_Pa": worst_s, "allowed_Pa": allow, "material": worst, "utilisation": worst_s / allow,
                "ok": bool(worst_s <= allow)})
