"""The cell's datum boards (physical facts the cell manual documents) and how they are attached to the render twin.

BENCH_BOARD    a checkerboard printed on the bench top (cols x rows squares, square size, centre, yaw)
FIXTURE_BOARD  a checkerboard plate on the bench behind the fixture, beside the bench board
HAND_PLATE     a checkerboard plate on each Panda's hand (its pose in the hand frame)
`board_ref` makes a render-layer scale reference of a board; `attach_ref` adds it to an MjSpec body (visual only).
"""
import numpy as np

__all__ = ["BENCH_BOARD", "FIXTURE_BOARD", "HAND_PLATE", "board_ref", "attach_ref"]

BENCH_BOARD = {"cols": 9, "rows": 6, "square_mm": 20.0, "pos": [0.46, 0.0, 0.0], "yaw_deg": 90.0, "thickness_mm": 3.0}
# the fixture board: `gap_m` beyond the robot's footprint grown by the bench plan's fixture margin, `side_m` towards the
# cell's +y from the fixture's y: beside the bench board for every design and every draw of the fixture (half the bench
# board's plate across y 0.110 m, the draw 0.010 m, half the fixture board's plate across y 0.029 m), so that no board's
# printed face lies in the plane of another where they would overlap
FIXTURE_BOARD = {"cols": 5, "rows": 4, "square_mm": 10.0, "margin_mm": 4.0, "thickness_mm": 2.0, "gap_m": 0.01, "side_m": 0.155}
HAND_PLATE = {"cols": 5, "rows": 4, "square_mm": 7.0, "margin_mm": 3.0, "thickness_mm": 1.5,
              "pos_in_hand_m": [-0.0335, 0.050, 0.020], "normal_in_hand": [-1.0, 0.0, 0.0], "cols_along_in_hand": [0.0, 1.0, 0.0]}


def board_ref(name, cols, rows, square_mm, margin_mm=None, thickness_mm=3.0):
    from .render import scale_refs as SR
    params = {"cols": int(cols), "rows": int(rows), "square_mm": float(square_mm), "thickness_mm": float(thickness_mm)}
    if margin_mm is not None:
        params["margin_mm"] = float(margin_mm)
    return SR.checkerboard(name, pos=(0.0, 0.0, 0.0), **params)


def attach_ref(spec, parent, ref, T_in_parent):
    """Attach a render-layer scale reference (its `parts()`: boxes / textured meshes) to `parent` (an MjsBody) at
    T_in_parent (4x4, the ref frame = the centre of the face it rests on, +z out of it). Visual only (group 2, no contacts,
    no mass). Returns the geom names."""
    import mujoco
    from .render import scale_refs as SR
    from ..controller import quat_from_rotmat
    pre = ref.name + "__"
    child = parent.add_body(name=ref.name, pos=list(np.asarray(T_in_parent, float)[:3, 3]), quat=quat_from_rotmat(np.asarray(T_in_parent, float)[:3, :3]))
    names = []
    for part in SR.parts(ref):
        mat = spec.add_material(name=pre + part.name, rgba=list(part.rgba), specular=part.specular, shininess=part.shininess,
                                reflectance=part.reflectance)
        if part.texture is not None:
            h, w = part.texture.shape[:2]
            tex = spec.add_texture(name=pre + part.name + "_tex", type=mujoco.mjtTexture.mjTEXTURE_2D, width=w, height=h, nchannel=3)
            tex.data = np.ascontiguousarray(part.texture, np.uint8).tobytes()
            mat.textures[mujoco.mjtTextureRole.mjTEXROLE_RGB] = tex.name
        kw = dict(name=pre + part.name, material=pre + part.name, contype=0, conaffinity=0, group=2, pos=list(part.pos), mass=0.0)
        if part.kind == "mesh":
            m = part.mesh
            mesh = spec.add_mesh(name=pre + part.name + "_mesh", uservert=m.vertices.reshape(-1).tolist(), userface=m.faces.reshape(-1).tolist())
            if m.uv is not None:
                mesh.usertexcoord = m.uv.reshape(-1).tolist()
                mesh.userfacetexcoord = m.faces.reshape(-1).tolist()
            mesh.inertia = mujoco.mjtMeshInertia.mjMESH_INERTIA_SHELL
            child.add_geom(type=mujoco.mjtGeom.mjGEOM_MESH, meshname=mesh.name, **kw)
        elif part.kind == "box":
            child.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[s / 2 for s in part.size], **kw)
        else:
            child.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[part.size[0], part.size[1] / 2, 0], **kw)
        names.append(pre + part.name)
    return names
