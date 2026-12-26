"""Which drawn parts of the station move with which physics body when the station is installed off its drawing.

The looks draw the station from the render bundle's tables (the Filament static set, the depth twin), made at the
drawing. Under an installation two kinds of physics body move: the conveyor (every part of it, by its placement) and
a fixed camera's mount (its hardware boxes, by its camera's position error). The looks follow them:

  * a visual of a conveyor class (``CONVEYOR_CLASSES``: the bundle's classes of the conveyor's own parts) moves with
    the conveyor's placement as a whole;
  * the package's own table ``CONVEYOR_PIECES`` names drawn parts of the conveyor that the render bundle gives
    another class (the bundle's files are untouched): for each row (a static-set material by its name and bundle
    class, a region of the drawing frame), every piece of that material (its triangles joined through vertices at
    one place, positions rounded to ``PIECE_DECIMALS`` decimals of a metre) that lies wholly inside the region moves
    with the conveyor's placement (``table_pieces``);
  * of any other visual, every triangle whose three vertices lie on the boxes of one body that moves (within
    ``ON_M`` of one of them, at the drawing: the conveyor's collision parts, a camera mount's hardware boxes) moves
    with that body, whatever the visual's class; the rest stays where it is drawn.

``mount_moves(station)`` reads the mounts' moves from the station as installed (its hardware boxes against the
drawing's, ``config.DEFAULTS``); ``mount_triangles(V, F, boxes)`` gives each triangle's mount (or -1);
``static_plan(meta, z)`` applies the rule to the Filament static set's materials (the engine and the tests use the
same plan). Pure numpy; nothing here opens a renderer.
"""

import numpy as np

__all__ = ["CONVEYOR_CLASSES", "CONVEYOR_PIECES", "PIECE_DECIMALS", "ON_M", "HANG_M", "mount_boxes", "moving_boxes",
           "mount_moves", "mount_triangles", "table_pieces", "static_plan", "moved_vertices"]

# the render bundle's classes that are the conveyor (drawn at its placement as installed)
CONVEYOR_CLASSES = ("belt", "conveyor")
# the package's own table of the conveyor's pieces in materials of another bundle class: (material name, bundle class,
# region low corner, region high corner; the drawing frame, m). The hall line's two short stretches that meet the
# station's conveyor at its two ends (y from +-1.3 m to +-1.6 m: belt top, side rails, side guides, rollers) are
# drawn as the conveyor's.
CONVEYOR_PIECES = (
    ("cw_factory_Conveyor_Belt_01_Top_line", "hall", (0.10, -1.65, 0.70), (0.80, 1.65, 1.00)),
    ("proc_galv", "hall", (0.10, -1.65, 0.70), (0.80, 1.65, 1.00)),
    ("proc_paint_graphite", "hall", (0.10, -1.65, 0.70), (0.80, 1.65, 1.00)),
    ("cc0_brushed", "hall", (0.10, -1.65, 0.70), (0.80, 1.65, 1.00)),
)
# vertices at one place join a piece: positions rounded to this many decimals of a metre (10 micrometres)
PIECE_DECIMALS = 5
# how far from a body's box a vertex may lie and still be on it (the boxes are the body's own collision boxes)
ON_M = 0.001
# how far from a camera mount's boxes a part may hang and still be the mount's (its cable, a hood)
HANG_M = 0.025


_BOXES = {}


def mount_boxes():
    """{camera: [(name, centre, half sizes)]} of the fixed cameras' mounts at the drawing (``installed.CAMERA_MOUNTS``
    over the drawing's hardware boxes)."""
    from .config import DEFAULTS
    from .installed import CAMERA_MOUNTS
    hw = {str(n): (np.asarray(c, float), np.asarray(h, float)) for n, c, h in DEFAULTS["world"]["hardware_boxes"]}
    return {cam: [(b, hw[b][0], hw[b][1]) for b in boxes if b in hw] for cam, boxes in CAMERA_MOUNTS.items()}


def moving_boxes():
    """{key: [(name, centre, half sizes)]} at the drawing of the bodies an installation moves: "conveyor" (its
    collision parts, ``installed.conveyor_parts``) and "mount:<camera>" (``mount_boxes``). Cached per process."""
    if "all" not in _BOXES:
        from .config import load_config
        from .installed import conveyor_parts
        out = {"conveyor": [(n, np.asarray(c, float), np.asarray(h, float)) for n, c, h in conveyor_parts(
            load_config(None))]}
        for cam, bs in mount_boxes().items():
            out["mount:%s" % cam] = bs
        _BOXES["all"] = out
    return _BOXES["all"]


def mount_moves(station) -> dict:
    """{camera: d (3,)} of the mounts an installation moves: a mount's boxes in the station as installed
    (``station.hardware``) against the drawing's; mounts that do not move are left out."""
    now = {str(n): np.asarray(c, float) for n, c, _h in (getattr(station, "hardware", None) or ())}
    out = {}
    for cam, boxes in mount_boxes().items():
        ds = [now[b] - c for b, c, _h in boxes if b in now]
        if ds and float(np.max(np.abs(ds[0]))) > 0.0:
            out[cam] = np.asarray(ds[0], float)
    return out


def _box_distance(P, centre, half):
    return np.linalg.norm(np.maximum(np.abs(np.asarray(P, float) - centre) - half, 0.0), axis=1)


def _near(V, bs, reach):
    """Per vertex: its distance to the nearest of the boxes ``bs`` (inf beyond ``reach`` of their joint extent)."""
    d = np.full(len(V), np.inf)
    lo = np.min([c - h for _n, c, h in bs], axis=0) - reach
    hi = np.max([c + h for _n, c, h in bs], axis=0) + reach
    idx = np.nonzero(np.all((V >= lo) & (V <= hi), axis=1))[0]
    for _n, c, h in bs:
        if len(idx):
            d[idx] = np.minimum(d[idx], _box_distance(V[idx], c, h))
    return d


def mount_triangles(V, F, boxes=None) -> np.ndarray:
    """Per triangle of the mesh (V vertices, F triangles as vertex indices): the index of the moving body (into the
    sorted keys of ``moving_boxes``) all three of whose vertices lie on one of its boxes (within ``ON_M``), else -1.
    A camera mount also takes the triangles hanging from it: all three vertices within ``HANG_M`` of the mount's
    boxes and nearer to them than to any other moving body (a cable, a hood)."""
    boxes = moving_boxes() if boxes is None else boxes
    V = np.asarray(V, float)
    F = np.asarray(F, np.int64).reshape(-1, 3)
    out = np.full(len(F), -1, np.int64)
    keys = sorted(boxes)
    reach = max(ON_M, HANG_M)
    D = np.stack([_near(V, boxes[k], reach) if boxes[k] else np.full(len(V), np.inf) for k in keys], axis=1) \
        if keys else np.zeros((len(V), 0))
    for k, key in enumerate(keys):
        tri = (D[:, k] <= ON_M)[F].all(axis=1) & (out < 0)
        out[tri] = k
    for k, key in enumerate(keys):
        if not key.startswith("mount:"):
            continue
        others = np.delete(D, k, axis=1)
        nearest = D[:, k] < (others.min(axis=1) if others.shape[1] else np.inf)
        tri = ((D[:, k] <= HANG_M) & nearest)[F].all(axis=1) & (out < 0)
        out[tri] = k
    return out


def _pieces(V, F):
    """Per triangle: the label of its piece (triangles joined through their edges, vertices at one place joined)."""
    _u, inv = np.unique(np.round(np.asarray(V, float), PIECE_DECIMALS), axis=0, return_inverse=True)
    inv = np.asarray(inv).ravel()
    ff = inv[np.asarray(F, np.int64).reshape(-1, 3)]
    parent = np.arange(int(inv.max()) + 1 if len(inv) else 0)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for a, b in np.concatenate([ff[:, [0, 1]], ff[:, [1, 2]]], axis=0):
        ra, rb = find(int(a)), find(int(b))
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    return np.array([find(int(a)) for a in ff[:, 0]], np.int64)


def table_pieces(name, cls, V, F) -> np.ndarray:
    """Per triangle of a static-set material (its name, its bundle class, its vertices V and triangles F): True when
    the triangle's piece lies wholly inside the region of a row of ``CONVEYOR_PIECES`` for that material (the piece
    moves with the conveyor); all False for a material the table does not name."""
    V = np.asarray(V, float)
    F = np.asarray(F, np.int64).reshape(-1, 3)
    out = np.zeros(len(F), bool)
    rows = [(np.asarray(lo, float), np.asarray(hi, float)) for n, c, lo, hi in CONVEYOR_PIECES
            if n == name and c == cls]
    if not rows or not len(F):
        return out
    lab = _pieces(V, F)
    for p in np.unique(lab):
        sel = lab == p
        P = V[np.unique(F[sel])]
        if any(np.all(P.min(0) >= lo) and np.all(P.max(0) <= hi) for lo, hi in rows):
            out |= sel
    return out


def static_plan(meta: dict, z: dict, boxes=None) -> list:
    """The Filament static set's materials as drawn parts: [(material index, triangle mask (bool per triangle of the
    material) or None for all, key)] with key "conveyor" (a conveyor class: the whole material; or the triangles of
    another class that lie on the conveyor's parts, and the pieces of ``CONVEYOR_PIECES``), "mount:<camera>" (the
    material's triangles on that mount) or None (still). A material with triangles on a moving body becomes one part
    per body and the rest."""
    boxes = moving_boxes() if boxes is None else boxes
    cams = sorted(boxes)
    plan = []
    for i, m in enumerate(meta["materials"]):
        if m["icnt"] == 0:
            continue
        if m["cls"] in CONVEYOR_CLASSES:
            plan.append((i, None, "conveyor"))
            continue
        v0, vc, i0, ic = m["vofs"], m["vcnt"], m["iofs"], m["icnt"]
        tri = mount_triangles(z["V"][v0:v0 + vc], z["I"][i0:i0 + ic], boxes)
        if "conveyor" in cams:                            # the table's pieces of the conveyor
            tri[table_pieces(m["name"], m["cls"], z["V"][v0:v0 + vc], z["I"][i0:i0 + ic])] = cams.index("conveyor")
        ks = sorted(set(int(k) for k in tri) - {-1})
        if not ks:
            plan.append((i, None, None))
            continue
        if (tri < 0).any():                               # the rest, when anything is left
            plan.append((i, tri < 0, None))
        for k in ks:
            plan.append((i, tri == k, cams[k]))
    return plan


def moved_vertices(V, F, cls, placement=None, moves=None, boxes=None):
    """(V2, F2) of a mesh as drawn under an installation: a conveyor class moved as a whole by ``placement`` (an
    ``installed.Placement``; None or zero: as drawn); else the triangles on a moving body moved with it (the
    conveyor's by ``placement``, a mount's by ``moves[camera]``; their vertices copied, so the still triangles keep
    theirs). Vertex counts may grow, never the number of meshes or of triangles."""
    V = np.asarray(V, np.float64)
    F = np.asarray(F, np.int64).reshape(-1, 3)
    if cls in CONVEYOR_CLASSES:
        if placement is None or placement.zero:
            return V, F
        return V @ np.asarray(placement.R, np.float64).T + np.asarray(placement.t, np.float64), F
    if not moves and (placement is None or placement.zero):
        return V, F
    boxes = moving_boxes() if boxes is None else boxes
    cams = sorted(boxes)
    tri = mount_triangles(V, F, boxes)
    if not (tri >= 0).any():
        return V, F
    V2, F2 = [V], F.copy()
    n = len(V)
    for k in sorted(set(int(x) for x in tri) - {-1}):
        key = cams[k]
        if key == "conveyor":
            if placement is None or placement.zero:
                continue
            move = lambda P: P @ np.asarray(placement.R, np.float64).T + np.asarray(placement.t, np.float64)  # noqa: E731
        else:
            d = (moves or {}).get(key[len("mount:"):])
            if d is None:
                continue
            move = lambda P, d=d: P + np.asarray(d, np.float64)  # noqa: E731
        sel = tri == k
        used = np.unique(F[sel])
        remap = np.full(len(V), -1, np.int64)
        remap[used] = n + np.arange(len(used))
        V2.append(move(V[used]))
        F2[sel] = remap[F[sel]]
        n += len(used)
    return np.concatenate(V2, axis=0), F2
