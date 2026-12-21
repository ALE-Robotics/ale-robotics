"""A compiled kit as one assembled robot (every mate fastened at its design pose): one MuJoCo body per rigid link, the
kit's collision pieces as mesh geoms, a hinge per joint. Used by the review for interference and the bay.

    rm = RobotModel(kit, mount=None)      # mount = {"xyz", "yaw_deg"}: R placed in S (default: R = world)
    rm.set_q({joint: rad})
    rm.penetrations()  -> [(depth m, body a, body b)] of contacts between pairs the standard checks
    rm.vertices_world() -> (N x 3) every collision vertex in the world frame
"""
import math
import os

import numpy as np


class RobotModel(object):
    def __init__(self, kit, mount=None, with_geoms=True):
        import mujoco
        self.mj = mujoco
        self.kit = kit
        bodies, kd = kit["bodies"], kit["dir"]
        link_of = {b: (bb.get("link") or b) for b, bb in bodies.items()}
        self.link_of = link_of
        jl = kit["joint_links"]
        # link tree: the base link (the base unit's link) at the root, then each arm's chain
        base_link = link_of["base"]
        parent_link, joint_of_link = {base_link: None}, {}
        for arm, js in kit["chains"].items():
            for j in js:
                pl, dl = link_of[jl[j][0]], link_of[jl[j][1]]
                parent_link[dl] = pl
                joint_of_link[dl] = j
        # a link joined by a bearing (a plate on a bearing that is co-welded at fastening) belongs to its weld partner
        self.links = [l for l in parent_link]
        origin = {base_link: np.zeros(3)}
        for l, j in joint_of_link.items():
            origin[l] = np.asarray(kit["joints"][j]["anchor_arm"], float)
        spec = mujoco.MjSpec()
        spec.compiler.degree = False
        spec.option.disableflags |= mujoco.mjtDisableBit.mjDSBL_FILTERPARENT
        spec.option.gravity = [0, 0, -9.81]
        T = np.eye(4)
        if mount:
            a = math.radians(float(mount["yaw_deg"]))
            T[:3, :3] = [[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]]
            T[:3, 3] = mount["xyz"]
        self.T_SR = T
        q = np.zeros(4)
        mujoco.mju_mat2Quat(q, T[:3, :3].flatten())
        frame = spec.worldbody.add_body(name="__R", pos=T[:3, 3].tolist(), quat=q.tolist())
        made = {}

        def make(l):
            if l in made:
                return made[l]
            pl = parent_link.get(l)
            pb = frame if pl is None else make(pl)
            po = np.zeros(3) if pl is None else origin[pl]
            b = pb.add_body(name="L:" + l, pos=(origin.get(l, np.zeros(3)) - po).tolist())
            if l in joint_of_link:
                j = joint_of_link[l]
                v = kit["joints"][j]
                b.add_joint(name=j, type=mujoco.mjtJoint.mjJNT_HINGE, axis=list(v["axis_arm"]), pos=[0, 0, 0], range=list(v["range"]),
                            limited=mujoco.mjtLimited.mjLIMITED_TRUE)
            made[l] = b
            return b

        for l in parent_link:
            make(l)
        self.geom_body = {}
        if with_geoms:
            for bn, bb in bodies.items():
                l = link_of[bn]
                if l not in made:
                    # a body on a bearing whose link is not in the chain: it rides on its parent's link
                    p = bb.get("parent")
                    while p is not None and link_of.get(p) not in made:
                        p = bodies[p].get("parent")
                    l = link_of[p] if p is not None else base_link
                lb = made[l]
                off = np.asarray(bb["T_design_arm"], float)[:3, 3] - origin.get(l, np.zeros(3))
                for i, f in enumerate(bb.get("collision") or []):
                    mn = "c:%s:%d" % (bn, i)
                    spec.add_mesh(name=mn, file=os.path.join(kd, f))
                    g = lb.add_geom(name=mn, type=mujoco.mjtGeom.mjGEOM_MESH, meshname=mn, pos=off.tolist(), mass=0.0)
                    g.margin = 0.0
                    self.geom_body[mn] = bn
        for l, b in made.items():
            b.add_geom(type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[1e-4, 0, 0], contype=0, conaffinity=0, mass=1e-3)
        spec.memory = 128 << 20            # the contact arena (a robot of many pieces close together at a margin)
        self.model = spec.compile()
        self.data = mujoco.MjData(self.model)
        m = self.model
        self.gb = np.array([self.geom_body.get(m.geom(g).name) for g in range(m.ngeom)], dtype=object)
        ex = set()
        for mm in kit["mates"]:
            if mm.get("exclude_pair", True):
                ex.add(frozenset((mm["carrier"], mm["part"])))
        for a, b in kit.get("extra_excludes", []):
            ex.add(frozenset((a, b)))
        self.excluded = ex
        self.joints = [m.joint(i).name for i in range(m.njnt)]

    def set_q(self, q):
        m, d = self.model, self.data
        d.qpos[:] = 0.0
        for n, v in q.items():
            if n in self.joints:
                d.qpos[m.jnt_qposadr[m.joint(n).id]] = v
        self.mj.mj_forward(m, d)

    def _check_contacts(self):
        """a contact buffer that overflowed has dropped contacts: the measurement did not complete"""
        if int(self.data.warning[self.mj.mjtWarning.mjWARN_CONTACTFULL].number) > 0:
            raise RuntimeError("the simulator's contact buffer overflowed (too many collision pieces in contact)")

    def penetrations(self):
        m, d = self.model, self.data
        self._check_contacts()
        out = {}
        for i in range(d.ncon):
            c = d.contact[i]
            a, b = self.gb[c.geom1], self.gb[c.geom2]
            if a is None or b is None or a == b:
                continue
            if frozenset((a, b)) in self.excluded:
                continue
            depth = -float(c.dist)
            if depth <= 0:
                continue
            key = tuple(sorted((a, b)))
            if depth > out.get(key, 0.0):
                out[key] = depth
        return sorted(((v, k[0], k[1]) for k, v in out.items()), reverse=True)

    def gaps(self, margin):
        """[(gap m, body a, body b)] of the pairs the standard checks whose collision pieces are closer than `margin`
        (a negative gap is a penetration), at the posture set last"""
        m, d = self.model, self.data
        old = m.geom_margin.copy()
        try:
            m.geom_margin[:] = float(margin)
            self.mj.mj_forward(m, d)
            self._check_contacts()
            out = {}
            for i in range(d.ncon):
                c = d.contact[i]
                a, b = self.gb[c.geom1], self.gb[c.geom2]
                if a is None or b is None or a == b or frozenset((a, b)) in self.excluded:
                    continue
                g = float(c.dist)
                key = tuple(sorted((a, b)))
                if g < out.get(key, float("inf")):
                    out[key] = g
        finally:
            m.geom_margin[:] = old
            self.mj.mj_forward(m, d)
        return sorted((v, k[0], k[1]) for k, v in out.items())

    def vertices_world(self):
        m, d = self.model, self.data
        pts = []
        for g in range(m.ngeom):
            if self.gb[g] is None or m.geom_type[g] != self.mj.mjtGeom.mjGEOM_MESH:
                continue
            k = m.geom_dataid[g]
            v = m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k] + m.mesh_vertnum[k]]
            R = d.geom_xmat[g].reshape(3, 3)
            pts.append(v @ R.T + d.geom_xpos[g])
        return np.vstack(pts) if pts else np.zeros((0, 3))
