"""Mesh measurements of the works: closure, volume and mass properties, wall thickness, fit of convex pieces.

Every function is deterministic (fixed sampling seeds) and works in metres.
"""
import contextlib
import math
import os

import numpy as np
import trimesh

MESH_SUFFIXES = (".stl", ".obj", ".ply")
STEP_SUFFIXES = (".step", ".stp")

# the most rounds of edge bisection the mesh library's voxeliser may take before it fills a solid (it bisects every
# edge longer than half a pitch and raises when edges are still longer after this many rounds); a limit, not a
# setting: a solid that fewer rounds fill gets the same cells. The package's one voxeliser, surface_voxel_grid,
# passes it.
VOXEL_SUBDIVISION_STEPS = 24

# the most faces one run of the mesh library's edge bisection is given to make, counted by an upper bound (a face
# whose longest edge needs r bisections to come under half a pitch makes at most 4^r faces): surface_voxel_grid runs
# the bisection on consecutive chunks of a mesh's faces whose bounds add up to at most this (a face whose bound alone
# is more is a chunk of its own), so that its memory follows a chunk and not the whole mesh; the cells do not depend
# on it
VOXEL_CHUNK_FACES = 4000000

# the state the mesh library's shared random generator is put into while the package's inside tests run: the
# library's inside test takes a second look, for the points whose two rays disagree, along a direction drawn from
# that generator (fixed_second_look)
SECOND_LOOK_SEED = 0


class MeshError(ValueError):
    """a mesh file the works cannot take (what is wrong with it)"""


def _read_stl(path):
    """(vertices (3n x 3), faces (n x 3)) of a binary or ASCII STL file, read strictly"""
    with open(path, "rb") as f:
        raw = f.read()
    if len(raw) >= 84:
        n = int(np.frombuffer(raw[80:84], "<u4")[0])
        if 84 + 50 * n == len(raw):
            if n == 0:
                raise MeshError("a binary STL with no triangles")
            rec = np.frombuffer(raw[84:], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count=n)
            V = rec["v"].reshape(-1, 3).astype(np.float64)
            return V, np.arange(3 * n, dtype=np.int64).reshape(-1, 3)
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise MeshError("neither a binary STL (its size does not match its triangle count) nor an ASCII STL")
    if not text.lstrip().lower().startswith("solid"):
        raise MeshError("neither a binary STL nor an ASCII STL (no 'solid' header)")
    vs = []
    for line in text.splitlines():
        t = line.split()
        if t and t[0].lower() == "vertex":
            if len(t) != 4:
                raise MeshError("an ASCII STL vertex line without three numbers")
            try:
                vs.append([float(t[1]), float(t[2]), float(t[3])])
            except ValueError:
                raise MeshError("an ASCII STL vertex that is not a number")
    if not vs or len(vs) % 3:
        raise MeshError("an ASCII STL whose vertices do not form triangles")
    V = np.asarray(vs, np.float64)
    return V, np.arange(len(V), dtype=np.int64).reshape(-1, 3)


def load_mesh(path, scale=1.0, max_triangles=None):
    """a solid file as one triangle mesh in metres (STL / OBJ / PLY in the unit `scale` converts to metres; STEP in the
    unit the file states, tessellated at 0.05 mm); MeshError when the file is not a mesh the works can take (no
    triangles, a non-finite coordinate, more than max_triangles)"""
    low = path.lower()
    if low.endswith(STEP_SUFFIXES):
        # a STEP file states its own length unit: the reader converts every STEP to millimetres, whatever `scale` says
        m = _load_step(path)
    elif low.endswith(".stl"):
        V, F = _read_stl(path)
        if max_triangles is not None and len(F) > max_triangles:
            raise MeshError("%d triangles (the cap is %d)" % (len(F), max_triangles))
        if not np.all(np.isfinite(V)):
            raise MeshError("a vertex coordinate that is not a finite number")
        m = trimesh.Trimesh(V * scale, F, process=True)
    else:
        m = trimesh.load(path, force="mesh", process=True)
        if not isinstance(m, trimesh.Trimesh):
            raise MeshError("no triangle mesh in the file")
        if scale != 1.0:
            m.apply_scale(scale)
    if len(m.faces) == 0:
        raise MeshError("no triangles")
    if max_triangles is not None and len(m.faces) > max_triangles:
        raise MeshError("%d triangles (the cap is %d)" % (len(m.faces), max_triangles))
    if not np.all(np.isfinite(m.vertices)):
        raise MeshError("a vertex coordinate that is not a finite number")
    if float(np.max(np.abs(m.vertices))) > 100.0:
        raise MeshError("a vertex more than 100 m from the origin (check the length unit)")
    return m


def write_stl(mesh, path):
    """the works' canonical form of a mesh file: binary STL, 80 zero bytes of header, float32 normals and vertices,
    attribute 0 (the same mesh always gives the same bytes)"""
    V = np.asarray(mesh.vertices, np.float64)
    F = np.asarray(mesh.faces, np.int64)
    T = V[F]
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(n, axis=1)
    n = np.where(ln[:, None] > 0, n / np.maximum(ln, 1e-300)[:, None], 0.0)
    rec = np.zeros(len(F), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    rec["n"] = n
    rec["v"] = T
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(b"\0" * 80)
        f.write(np.array([len(F)], "<u4").tobytes())
        f.write(rec.tobytes())
    os.replace(tmp, path)


def check_canonical_stl(path, max_bytes=64 << 20):
    """None when the file is in the works' canonical form (binary STL, zero header, size matching its count, finite
    numbers, attributes 0), else what is wrong (a check without a mesh parser)"""
    if os.path.islink(path) or not os.path.isfile(path):
        return "not a regular file"
    size = os.path.getsize(path)
    if size < 84 or size > max_bytes:
        return "size %d" % size
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:80] != b"\0" * 80:
        return "header not canonical"
    n = int(np.frombuffer(raw[80:84], "<u4")[0])
    if 84 + 50 * n != size or n == 0:
        return "triangle count does not match the size"
    rec = np.frombuffer(raw[84:], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count=n)
    if not (np.all(np.isfinite(rec["n"])) and np.all(np.isfinite(rec["v"]))) or np.any(rec["a"] != 0):
        return "non-finite numbers or attributes"
    return None


def _raise_if_refused(e):
    """a refused allocation that a library raised as another exception (gateutil.allocation_refused) leaves as
    MemoryError, the works' memory limit: never a finding about the file"""
    from . import gateutil
    if gateutil.allocation_refused(e):
        raise MemoryError(str(e)[:200])


def _library_words(e, limit):
    """" (<the first line of a library's message, its first `limit` characters>)" where an item may show it
    (gateutil.shown_message: no path in it), else "" """
    from . import gateutil
    msg = gateutil.shown_message((str(e).splitlines() or [""])[0][:limit])
    return " (%s)" % msg if msg else ""


def piece_problem(mesh):
    """None when a collision piece is a usable convex body (at least four points not in one plane, a hull of positive
    volume), else what is wrong"""
    V = np.asarray(mesh.vertices, float)
    if len(V) < 4:
        return "fewer than 4 vertices"
    if not np.all(np.isfinite(V)):
        return "a non-finite vertex"
    try:
        from scipy.spatial import ConvexHull
        h = ConvexHull(V)
    except MemoryError:
        raise                   # the works' memory limit: never a default
    except Exception as e:  # noqa: BLE001 - qhull refuses flat or degenerate point sets
        _raise_if_refused(e)
        return "its points span no volume" + _library_words(e, 80)
    if not (h.volume > 1e-12):
        return "its convex hull has no volume (%.3g m^3)" % h.volume
    return None


def _load_step(path):
    """a STEP file's solids as one mesh in metres: the reader converts the file's own length unit to millimetres"""
    import cadquery as cq
    try:
        wp = cq.importers.importStep(path)
    except MemoryError:
        raise                   # the works' memory limit: never a default
    except Exception as e:  # noqa: BLE001 - the STEP reader's refusal of the file
        _raise_if_refused(e)
        raise MeshError("the STEP reader cannot read the file" + _library_words(e, 120))
    shapes = wp.vals()
    if not shapes:
        raise MeshError("no solid in the STEP file")
    shape = shapes[0] if len(shapes) == 1 else cq.Compound.makeCompound(shapes)
    vs, fs = shape.tessellate(0.05, 0.1)
    v = np.array([[p.x, p.y, p.z] for p in vs], float) * 1e-3
    if len(fs) == 0:
        raise MeshError("no triangles in the STEP file's solids")
    return trimesh.Trimesh(v, np.array(fs, np.int64), process=True)


def boundary_edges(m):
    """edges used by exactly one triangle (the open boundary) and their total length"""
    e = m.edges_sorted
    u, c = np.unique(e, axis=0, return_counts=True)
    b = u[c == 1]
    L = float(np.linalg.norm(m.vertices[b[:, 0]] - m.vertices[b[:, 1]], axis=1).sum()) if len(b) else 0.0
    return b, L


def split_shells(m):
    """the mesh's shells (its faces joined across shared edges) as meshes, in the order of their first face. The
    components are found by one named engine, scipy's connected_components on the face adjacency (no library loop
    that tries engines and catches their errors); each shell keeps its faces in the mesh's order and its vertices in
    the order of their indices"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    F = np.asarray(m.faces, np.int64).reshape(-1, 3)
    V = np.asarray(m.vertices, float)
    n = len(F)
    if n == 0:
        return []
    adj = np.asarray(m.face_adjacency, np.int64).reshape(-1, 2)
    g = coo_matrix((np.ones(len(adj), np.int8), (adj[:, 0], adj[:, 1])), shape=(n, n)).tocsr()
    k, lab = connected_components(g, directed=False)
    order = np.argsort(lab, kind="stable")
    cuts = np.cumsum(np.bincount(lab, minlength=k))[:-1]
    out = []
    for idx in np.split(order, cuts):
        f = F[idx]
        u, inv = np.unique(f.reshape(-1), return_inverse=True)
        out.append(trimesh.Trimesh(V[u], inv.reshape(-1, 3), process=False))
    return out


def _shells(m):
    """(outer shells: closed with positive volume, cavities: closed inner shells of negative volume that lie inside an
    outer shell, stray: every other shell of negative volume) as lists of meshes"""
    parts = split_shells(m)
    outer = [p for p in parts if p.volume > 1e-12 and p.is_watertight]
    cav, stray = [], []
    for p in parts:
        if not p.volume < -1e-12:
            continue
        inside = False
        if p.is_watertight and outer:
            pt = np.asarray(p.vertices[:1], float)
            lo, hi = p.bounds
            for o in outer:
                olo, ohi = o.bounds
                if np.all(lo >= olo - 1e-9) and np.all(hi <= ohi + 1e-9) and bool(points_inside(o, pt)[0]):
                    inside = True
                    break
        (cav if inside else stray).append(p)
    return outer, cav, stray, len(parts)


def cavities(m):
    """the sealed cavities of a solid (closed inner shells with their faces turned inward, inside an outer shell), each
    as a closed mesh of positive volume"""
    _o, cav, _s, _n = _shells(m)
    out = []
    for c in cav:
        c = c.copy()
        c.invert()
        out.append(c)
    return out


def closure(m):
    """how closed a solid's surface is: the open boundary's length, the vector area relative to the area (0 for a closed
    surface), the signed volume (a sealed cavity's volume is taken out), the sealed cavities (closed inner shells inside
    an outer shell) and the shells that enclose no material (negative volume and no cavity)"""
    _, L = boundary_edges(m)
    S = float(np.linalg.norm((m.area_faces[:, None] * m.face_normals).sum(0)))
    _outer, cav, stray, nparts = _shells(m)
    neg = [float(p.volume) for p in stray]
    return {"boundary_length_m": L, "vector_area_rel": S / max(float(m.area), 1e-18), "volume_m3": float(m.volume),
            "shells": nparts, "cavities": len(cav), "cavity_volume_m3": float(-sum(float(p.volume) for p in cav)),
            "negative_shells": len(neg), "negative_volume_m3": float(sum(neg)), "area_m2": float(m.area)}


def mass_properties(items):
    """items = [(mesh, density kg/m^3 or None, fixed mass kg or None)]; a mesh's material by its density, or a fixed mass
    spread over the mesh's volume (a bought module). -> (mass, com (3), inertia about the com (3x3)) in the meshes' frame"""
    M, mom, I0 = 0.0, np.zeros(3), np.zeros((3, 3))
    for mesh, rho, fixed in items:
        vol = float(mesh.volume)
        if vol <= 0:
            continue
        mk = float(fixed) if fixed is not None else float(rho) * vol
        c = np.asarray(mesh.center_mass, float)
        Ic = np.asarray(mesh.moment_inertia, float) / float(mesh.mass) * mk
        M += mk
        mom += mk * c
        I0 += Ic + mk * (np.dot(c, c) * np.eye(3) - np.outer(c, c))
    if M <= 0:
        return 0.0, np.zeros(3), np.eye(3) * 1e-6
    com = mom / M
    Ic = I0 - M * (np.dot(com, com) * np.eye(3) - np.outer(com, com))
    return M, com, Ic


def principal(Ic):
    """(diag (3), quat wxyz) of an inertia tensor (the kit's convention: eigenvalues ascending, a right-handed frame)"""
    import mujoco
    w, V = np.linalg.eigh(0.5 * (Ic + Ic.T))
    if np.linalg.det(V) < 0:
        V[:, 0] *= -1
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, V.flatten())
    return np.maximum(w, 1e-7), q


def wall_thickness(m, n=3000, seed=0):
    """thickness of the solid at area-weighted surface samples: the distance along the inward normal to the next surface
    (rays from just inside the surface). -> array of thicknesses (m; inf where the ray meets nothing)"""
    if len(m.faces) == 0:
        return np.zeros(0)
    pts, fi = trimesh.sample.sample_surface(m, n, seed=seed)
    nr = m.face_normals[fi]
    org = pts - nr * 1e-6
    hits, ray_i, _ = m.ray.intersects_location(org, -nr, multiple_hits=True)
    t = np.full(len(pts), np.inf)
    if len(hits):
        d = np.einsum("ij,ij->i", hits - org[ray_i], -nr[ray_i])
        ok = d > 2e-6
        for i, dd in zip(ray_i[ok], d[ok]):
            if dd < t[i]:
                t[i] = dd
    return t


def thin_share(t, wall):
    """the share of surface samples thinner than `wall` (rays that met nothing are not counted as thin)"""
    if len(t) == 0:
        return 0.0
    return float(np.mean(t < wall))


def hull_contains(h, P, tol=0.0):
    """points of P inside the convex hull mesh h (half-space test)"""
    eq_n = h.face_normals
    eq_d = np.einsum("ij,ij->i", eq_n, h.triangles[:, 0, :])
    return np.all(P @ eq_n.T - eq_d <= tol, axis=1)


@contextlib.contextmanager
def fixed_second_look():
    """the mesh library's inside test with one fixed second look: inside the block the library's shared random
    generator is in the one state that SECOND_LOOK_SEED gives it, so that the test's second look (for the points whose
    two rays disagree while neither meets nothing) takes the same direction in every call; at the block's end the
    generator's own state of before is put back, so that no other user of it is moved. A point whose two rays agree
    gets the library's answer as it is. Every call of the package that reaches the library's inside test (a mesh's
    `contains`, the proximity query's `signed_distance`) is made inside it."""
    bg = trimesh.util.random_generator().bit_generator
    before = bg.state
    bg.state = type(bg)(SECOND_LOOK_SEED).state
    try:
        yield
    finally:
        bg.state = before


def points_inside(mesh, P):
    """for each point of P (n x 3) whether it lies inside the closed mesh: the mesh library's inside test (ray parity,
    `mesh.contains`), made with one fixed second look (fixed_second_look)"""
    with fixed_second_look():
        return mesh.contains(P)


def _subdivided_faces_bound(V, F, max_edge):
    """for each face an upper bound of the faces the library's edge bisection makes of it: 4^r, r the bisections its
    longest edge needs to come under max_edge (0 when it is not longer)"""
    t = V[F]
    e = np.sqrt(((t - np.roll(t, 1, axis=1)) ** 2).sum(axis=2)).max(axis=1)
    return 4.0 ** np.ceil(np.log2(np.maximum(e / max_edge, 1.0)))


def surface_voxel_grid(mesh, pitch):
    """the mesh library's voxel grid of a mesh's surface at `pitch`, TO BE FILLED by the caller (`.fill()`): the cells
    that `mesh.voxelized(pitch, max_iter=VOXEL_SUBDIVISION_STEPS)` marks (the library's edge bisection,
    trimesh.remesh.subdivide_to_size with max_edge = pitch / 2 and up to VOXEL_SUBDIVISION_STEPS rounds, every vertex
    divided by the pitch and rounded to a whole cell, the rows made unique, the grid's origin the smallest index), with
    the bisection run on consecutive chunks of the mesh's faces (at most VOXEL_CHUNK_FACES faces made a chunk, by the
    bound of _subdivided_faces_bound) and the chunks' cells united with the cells of every vertex of the mesh (a face
    naming it or not). The library bisects each face from its own three corners (an edge is split by its own length
    alone, at the middle of its two ends), so after the fill the grid's matrix, translation and points are the
    library's, element for element, and the memory follows a chunk; only the ORDER of the sparse indices before the
    fill is another. A face that needs more rounds raises the library's ValueError ("max_iter exceeded!"); a mesh
    without a vertex raises a ValueError. Both constants are read when it is called."""
    V = np.asarray(mesh.vertices, dtype=np.float64).reshape(-1, 3)
    F = np.asarray(mesh.faces, dtype=np.int64).reshape(-1, 3)
    max_edge = pitch / 2.0
    cap = float(VOXEL_CHUNK_FACES)
    hits = [np.round(V / pitch).astype(int)]
    if len(F):
        bound = np.cumsum(_subdivided_faces_bound(V, F, max_edge))
        start, n = 0, len(F)
        while start < n:
            base = float(bound[start - 1]) if start else 0.0
            end = max(start + 1, min(n, int(np.searchsorted(bound, base + cap, side="right"))))
            u, inv = np.unique(F[start:end], return_inverse=True)
            v, _f = trimesh.remesh.subdivide_to_size(V[u], np.asarray(inv).reshape(-1, 3), max_edge=max_edge,
                                                     max_iter=VOXEL_SUBDIVISION_STEPS)
            h = np.round(v[len(u):] / pitch).astype(int)          # the midpoints: the corners are in hits[0]
            if len(h):
                hits.append(h[trimesh.grouping.unique_rows(h)[0]])
            start = end
    hit = np.vstack(hits)
    occ = hit[trimesh.grouping.unique_rows(hit)[0]]
    origin_index = occ.min(axis=0)
    return trimesh.voxel.base.VoxelGrid(
        trimesh.voxel.encoding.SparseBinaryEncoding(occ - origin_index),
        transform=trimesh.transformations.scale_and_translate(scale=pitch, translate=origin_index * pitch))


def solid_grid(solid, max_cells=320, min_pitch=0.001):
    """the solid as filled voxels: (filled bool grid, origin of cell 0, pitch); the pitch is 1 mm or the solid's largest
    extent / max_cells, whichever is coarser; the surface's cells are the mesh library's voxeliser's with up to
    VOXEL_SUBDIVISION_STEPS rounds of edge bisection, made on chunks of faces (surface_voxel_grid), then filled"""
    ext = float(np.max(solid.extents))
    pitch = max(min_pitch, ext / max_cells)
    vg = surface_voxel_grid(solid, pitch).fill()
    mat = np.asarray(vg.matrix, bool)
    origin = np.asarray(vg.translation, float)          # centre of cell (0, 0, 0)
    remove_cavity_cells(solid, mat, origin, pitch)
    return mat, origin, pitch


def remove_cavity_cells(solid, mat, origin, pitch):
    """clear the cells of a filled voxel grid whose centres lie in a sealed cavity of the solid (the fill closes them)"""
    for c in cavities(solid):
        lo, hi = c.bounds
        i0 = np.maximum(0, np.floor((lo - origin) / pitch).astype(int))
        i1 = np.minimum(np.array(mat.shape) - 1, np.ceil((hi - origin) / pitch).astype(int))
        if np.any(i1 < i0):
            continue
        idx = np.argwhere(mat[i0[0]:i1[0] + 1, i0[1]:i1[1] + 1, i0[2]:i1[2] + 1]) + i0
        if len(idx) == 0:
            continue
        P = origin + idx * pitch
        inside = points_inside(c, P)
        mat[tuple(idx[inside].T)] = False
    return mat


def piece_fit(solid, hulls, margin, n=4000, seed=0):
    """how well convex pieces stand for a solid (voxels of the solid at 1 mm or finer than 1/320 of its size):
    `coverage` = the share of the solid's volume inside some piece; `overshoot` = the share of the pieces' volume
    farther than `margin` from the solid; `n` samples each"""
    from scipy.ndimage import distance_transform_edt
    rng = np.random.default_rng(seed)
    out = {"coverage": 0.0, "overshoot": 1.0, "pieces": len(hulls)}
    if not hulls or solid.volume <= 0:
        return out
    mat, org, pitch = solid_grid(solid)
    pad = int(math.ceil(margin / pitch)) + 2
    M = np.pad(mat, pad)
    org = org - pad * pitch
    dist_out = distance_transform_edt(~M) * pitch           # distance of a cell from the solid (0 inside)
    idx = np.argwhere(M)
    if len(idx) == 0:
        return out
    pick = idx[rng.choice(len(idx), size=min(n, len(idx)), replace=False)]
    S = org + pick * pitch
    cov = np.zeros(len(S), bool)
    for h in hulls:
        cov |= hull_contains(h, S, tol=1e-9)
    vols = np.array([max(float(h.volume), 0.0) for h in hulls])
    if vols.sum() <= 0:
        return out
    k = np.maximum(1, np.round(n * vols / vols.sum()).astype(int))
    Q = []
    for h, kk in zip(hulls, k):
        hl, hh = h.bounds
        R = hl + rng.random((int(kk) * 8 + 32, 3)) * (hh - hl)
        R = R[hull_contains(h, R)][:kk]
        Q.append(R)
    Q = np.vstack(Q) if Q else np.zeros((0, 3))
    if len(Q) == 0:
        return out
    g = np.round((Q - org) / pitch).astype(int)
    inside = np.all((g >= 0) & (g < np.array(M.shape)), axis=1)
    dq = np.full(len(Q), np.inf)
    dq[inside] = dist_out[g[inside, 0], g[inside, 1], g[inside, 2]]
    out["coverage_volume"] = float(cov.mean())
    out["overshoot"] = float(np.mean(dq > margin + 0.5 * pitch))
    out["pitch_m"] = pitch
    # surface coverage: area-weighted samples of the solid's surface inside some piece grown by 1 mm
    P, _fi = trimesh.sample.sample_surface(solid, n, seed=seed)
    cs = np.zeros(len(P), bool)
    for h in hulls:
        cs |= hull_contains(h, P, tol=0.001)
    out["coverage"] = float(cs.mean())
    return out


def _hull_planes(h):
    N = np.asarray(h.face_normals, float)
    d = np.einsum("ij,ij->i", N, np.asarray(h.triangles, float)[:, 0, :])
    return N, d


def distance_to_hulls(P, hulls, inside_tol=1e-7):
    """the Euclidean distance of every point of P to the union of the convex hulls (0 inside one). The largest plane
    distance of a hull is a lower bound of a point's distance to it; hulls are visited in that order and the exact
    distance to a hull's surface (distance_to_triangles: the package's own, no library wrapper) is taken while its
    bound is below the best distance found (so the result is exact)"""
    P = np.asarray(P, float)
    n = len(P)
    if n == 0:
        return np.zeros(0)
    if not hulls:
        return np.full(n, np.inf)
    LB = np.empty((n, len(hulls)))
    for j, h in enumerate(hulls):
        N, d = _hull_planes(h)
        LB[:, j] = np.max(P @ N.T - d, axis=1)
    best = np.full(n, np.inf)
    inside = np.any(LB <= inside_tol, axis=1)
    best[inside] = 0.0
    order = np.argsort(LB, axis=1)
    todo = ~inside
    rows = np.arange(n)
    for r in range(len(hulls)):
        cand = order[:, r]
        todo &= LB[rows, cand] < best
        if not np.any(todo):
            break
        for j in np.unique(cand[todo]):
            sel = np.where(todo & (cand == j))[0]
            dist = distance_to_triangles(P[sel], np.asarray(hulls[j].triangles, float))
            best[sel] = np.minimum(best[sel], dist)
    return best


def _closest_on_triangles(X, A, B, C):
    """the closest point of each triangle (A[i], B[i], C[i]) to the point X[i] (all k x 3), by the triangle's Voronoi
    regions (vertices, edges, face; Ericson's order)"""
    ab, ac = B - A, C - A
    ap, bp, cp = X - A, X - B, X - C
    d1, d2 = np.einsum("ij,ij->i", ab, ap), np.einsum("ij,ij->i", ac, ap)
    d3, d4 = np.einsum("ij,ij->i", ab, bp), np.einsum("ij,ij->i", ac, bp)
    d5, d6 = np.einsum("ij,ij->i", ab, cp), np.einsum("ij,ij->i", ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2

    def ratio(num, den):
        ok = den != 0
        return np.clip(np.where(ok, num / np.where(ok, den, 1.0), 0.0), 0.0, 1.0)
    den = va + vb + vc
    okf = den != 0
    v_f = np.where(okf, vb / np.where(okf, den, 1.0), 0.0)
    w_f = np.where(okf, vc / np.where(okf, den, 1.0), 0.0)
    Q = A + v_f[:, None] * ab + w_f[:, None] * ac
    regions = [((d1 <= 0) & (d2 <= 0), A),
               ((d3 >= 0) & (d4 <= d3), B),
               ((vc <= 0) & (d1 >= 0) & (d3 <= 0), A + ratio(d1, d1 - d3)[:, None] * ab),
               ((d6 >= 0) & (d5 <= d6), C),
               ((vb <= 0) & (d2 >= 0) & (d6 <= 0), A + ratio(d2, d2 - d6)[:, None] * ac),
               ((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), B + ratio(d4 - d3, (d4 - d3) + (d5 - d6))[:, None] * (C - B))]
    decided = np.zeros(len(X), bool)
    for cnd, R in regions:
        take = cnd & ~decided
        Q[take] = R[take]
        decided |= take
    bad = ~decided & ~okf                       # a triangle without area that no region decided: its nearest vertex
    if np.any(bad):
        Vs = np.stack([A[bad], B[bad], C[bad]], axis=1)
        k = np.argmin(np.linalg.norm(Vs - X[bad][:, None, :], axis=2), axis=1)
        Q[bad] = Vs[np.arange(len(k)), k]
    return Q


def distance_to_triangles(P, T, max_pairs=400000):
    """the exact Euclidean distance of every point of P (n x 3) to the nearest of the triangles T (m x 3 x 3), numpy
    only (no library call that could hide an error). A triangle whose plane lies farther from a point than the point's
    nearest vertex cannot hold its closest point and is left out; for every other pair the closest point of the
    triangle is computed exactly (_closest_on_triangles). Points in chunks of at most max_pairs pairs."""
    P = np.asarray(P, float)
    T = np.asarray(T, float)
    n, m = len(P), len(T)
    out = np.full(n, np.inf)
    if n == 0 or m == 0:
        return out
    A, B, C = T[:, 0, :], T[:, 1, :], T[:, 2, :]
    Nr = np.cross(B - A, C - A)
    nl = np.linalg.norm(Nr, axis=1)
    flat = nl <= 1e-300
    Nr = Nr / np.where(flat, 1.0, nl)[:, None]
    dd = np.einsum("ij,ij->i", Nr, A)
    V = T.reshape(-1, 3)
    step = max(1, int(max_pairs) // max(m, len(V)))
    for i0 in range(0, n, step):
        X = P[i0:i0 + step]
        ub = np.sqrt(np.min(np.einsum("ijk,ijk->ij", X[:, None, :] - V[None], X[:, None, :] - V[None]), axis=1))
        S = np.abs(X @ Nr.T - dd[None, :])
        cand = (S <= ub[:, None] * (1.0 + 1e-9) + 1e-12) | flat[None, :]
        ii, jj = np.nonzero(cand)
        Q = _closest_on_triangles(X[ii], A[jj], B[jj], C[jj])
        D = np.linalg.norm(X[ii] - Q, axis=1)
        best = ub.copy()
        np.minimum.at(best, ii, D)
        out[i0:i0 + step] = best
    return out


def surface_points(meshes, n=6000, seed=0, keep=None, max_vertices=20000):
    """area-weighted samples of the meshes' surfaces and their vertices (every k-th when there are more than
    max_vertices), optionally only the points where keep(points) holds -> (m x 3)"""
    meshes = [m for m in meshes if m is not None and len(m.faces)]
    if not meshes:
        return np.zeros((0, 3))
    areas = np.array([float(m.area) for m in meshes])
    tot = max(float(areas.sum()), 1e-18)
    out = []
    for i, m in enumerate(meshes):
        k = max(16, int(round(n * areas[i] / tot)))
        S, _fi = trimesh.sample.sample_surface(m, k, seed=seed + i)
        V = np.asarray(m.vertices, float)
        if len(V) > max_vertices:
            V = V[:: int(math.ceil(len(V) / float(max_vertices)))]
        out += [np.asarray(S, float), V]
    P = np.vstack(out)
    if keep is not None:
        P = P[keep(P)]
    return P


def piece_cover(solid, hulls, n=6000, seed=0, surface=None, near_m=0.003):
    """how convex pieces cover a body (the build standard's cover rule): `cover_m` = the largest distance of a point of
    the body's surface (area-weighted samples and the solid's vertices) from the pieces' union; `far_share` = the share
    of those points farther than `near_m` from it; `overhang_m` = the largest distance of a point of the pieces (their
    vertices and volume samples) outside the solid, the solid as filled voxels of 1 mm (or of 1/320 of its largest
    extent when coarser; the pitch is reported); `covered_1mm` = the share of surface points within 1 mm of the union"""
    from scipy.ndimage import distance_transform_edt
    out = {"pieces": len(hulls), "cover_m": float("inf"), "far_share": 1.0, "overhang_m": float("inf"), "covered_1mm": 0.0}
    if not hulls or solid is None or len(solid.faces) == 0:
        return out
    P = surface_points([solid], n=n, seed=seed) if surface is None else np.asarray(surface, float)
    dist = distance_to_hulls(P, hulls)
    out["cover_m"] = float(dist.max()) if len(dist) else float("inf")
    out["far_share"] = float(np.mean(dist > near_m)) if len(dist) else 1.0
    out["covered_1mm"] = float(np.mean(dist <= 1e-3)) if len(dist) else 0.0
    out["surface_points"] = int(len(P))
    mat, org, pitch = solid_grid(solid)
    pad = int(math.ceil(0.25 / pitch)) if pitch > 0 else 0
    pad = min(max(pad, 8), 64)
    M = np.pad(mat, pad)
    org = org - pad * pitch
    dist_out = distance_transform_edt(~M) * pitch
    rng = np.random.default_rng(seed)
    Q = []
    for h in hulls:
        Q.append(np.asarray(h.vertices, float))
        hl, hh = h.bounds
        R = hl + rng.random((256, 3)) * (hh - hl)
        Q.append(R[hull_contains(h, R)])
    Q = np.vstack(Q)
    g = np.round((Q - org) / pitch).astype(int)
    inside = np.all((g >= 0) & (g < np.array(M.shape)), axis=1)
    dq = np.full(len(Q), np.inf)
    dq[inside] = dist_out[g[inside, 0], g[inside, 1], g[inside, 2]]
    # a point beyond the padded grid lies at least the pad's width outside: its distance to the solid's box bounds it
    if np.any(~inside):
        lo, hi = solid.bounds
        far = np.linalg.norm(np.maximum(0.0, np.maximum(lo - Q[~inside], Q[~inside] - hi)), axis=1)
        dq[~inside] = np.maximum(far, pad * pitch)
    out["overhang_m"] = max(0.0, float(dq.max()) - 0.5 * pitch)
    out["pitch_m"] = float(pitch)
    return out


def clip_hull_above(h, z0):
    """the part of a convex hull with z >= z0 (a convex hull again, or None when less than a volume is left): the
    vertices above the plane and the points where the hull's edges cross it"""
    V = np.asarray(h.vertices, float)
    above = V[:, 2] >= z0
    if not np.any(above):
        return None
    if np.all(above):
        return h.copy()
    E = np.asarray(h.edges_unique, int)
    a, b = V[E[:, 0]], V[E[:, 1]]
    cross = (a[:, 2] - z0) * (b[:, 2] - z0) < 0
    t = (z0 - a[cross, 2]) / (b[cross, 2] - a[cross, 2])
    X = a[cross] + t[:, None] * (b[cross] - a[cross])
    X[:, 2] = z0
    pts = np.vstack([V[above], X])
    if len(pts) < 4:
        return None
    try:
        c = trimesh.convex.convex_hull(pts)
    except MemoryError:
        raise                   # the works' memory limit: never a default
    except Exception as e:  # noqa: BLE001 - a flat remainder: no piece
        _raise_if_refused(e)
        return None
    if not (float(c.volume) > 1e-10):
        return None
    return c


def piece_fit_rays(solid, hulls, margin, n=4000, seed=0):
    """the same measure by ray parity and closest points (slow; a cross-check of piece_fit)"""
    rng = np.random.default_rng(seed)
    out = {"coverage": 0.0, "overshoot": 1.0, "pieces": len(hulls)}
    if not hulls or solid.volume <= 0:
        return out
    # samples inside the solid: rejection in its box (ray parity of the solid's surface)
    lo, hi = solid.bounds
    P = lo + rng.random((n * 4, 3)) * (hi - lo)
    inside = points_inside(solid, P)
    S = P[inside][:n]
    if len(S) == 0:
        return out
    cov = np.zeros(len(S), bool)
    for h in hulls:
        cov |= hull_contains(h, S)
    # samples inside the pieces, volume-weighted
    vols = np.array([max(float(h.volume), 0.0) for h in hulls])
    if vols.sum() <= 0:
        return out
    k = np.maximum(1, np.round(n * vols / vols.sum()).astype(int))
    Q = []
    for h, kk in zip(hulls, k):
        hl, hh = h.bounds
        R = hl + rng.random((int(kk) * 6 + 20, 3)) * (hh - hl)
        R = R[hull_contains(h, R)][:kk]
        Q.append(R)
    Q = np.vstack(Q) if Q else np.zeros((0, 3))
    if len(Q) == 0:
        return out
    q_in = points_inside(solid, Q)
    far = np.zeros(len(Q), bool)
    if np.any(~q_in):
        pq = trimesh.proximity.ProximityQuery(solid)
        _, dist, _ = pq.on_surface(Q[~q_in])
        far[~q_in] = dist > margin
    out["coverage"] = float(cov.mean())
    out["overshoot"] = float(far.mean())
    return out


def min_width(vertices):
    """the smallest width of a point set over the facet normals of its convex hull (m) and that direction"""
    h = trimesh.convex.convex_hull(np.asarray(vertices, float))
    N = h.face_normals
    w = h.vertices @ N.T
    W = w.max(0) - w.min(0)
    i = int(np.argmin(W))
    return float(W[i]), N[i]


def transform_points(T, P):
    T = np.asarray(T, float)
    return np.asarray(P, float) @ T[:3, :3].T + T[:3, 3]


def rot_about(axis, ang):
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * K @ K
