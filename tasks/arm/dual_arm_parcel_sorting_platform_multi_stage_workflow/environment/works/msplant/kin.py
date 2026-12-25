"""Kinematic and static queries on a compiled robot model (the plant's own, or any model with the same joints).

`Kin(model, joints, tool_sites)` keeps its own MjData, so queries never disturb a running simulation.
  fk(q)                        {side: 4x4 tool pose} at joint vector q (the model's joint coordinates)
  ik(side, T, q0, ...)         damped least squares on the tool site's pose; returns (q, pos_err, ang_err)
  gravity(q)                   static joint torques (gravity only) at q, in joint coordinates
  contacts(q, margin=0)        robot self-contacts at q: [(geom a, geom b, distance)]
"""
import math

import numpy as np

from .geom import angle_between


def _rotvec(R):
    c = max(-1.0, min(1.0, (np.trace(R) - 1.0) / 2.0))
    a = math.acos(c)
    if a < 1e-9:
        return np.zeros(3)
    v = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    s = math.sin(a)
    if s < 1e-6:
        # near pi: from the symmetric part
        M = (R + np.eye(3)) / 2.0
        i = int(np.argmax(np.diag(M)))
        v = M[:, i] / math.sqrt(max(M[i, i], 1e-12))
        return v * a
    return v / (2.0 * s) * a


class Kin:
    def __init__(self, model, joints, tool_sites):
        import mujoco
        self.mj = mujoco
        self.m = model
        self.d = mujoco.MjData(model)
        self.joints = list(joints)
        self.jid = np.array([model.joint(j).id for j in self.joints])
        self.qadr = model.jnt_qposadr[self.jid]
        self.dadr = model.jnt_dofadr[self.jid]
        self.lo = model.jnt_range[self.jid, 0].copy()
        self.hi = model.jnt_range[self.jid, 1].copy()
        self.site = {s: model.site(n).id for s, n in tool_sites.items()}
        self.jac_p = np.zeros((3, model.nv))
        self.jac_r = np.zeros((3, model.nv))

    def set_q(self, q):
        self.d.qpos[:] = self.m.qpos0
        self.d.qpos[self.qadr] = q
        self.mj.mj_kinematics(self.m, self.d)

    def fk(self, q):
        self.set_q(q)
        out = {}
        for s, i in self.site.items():
            T = np.eye(4)
            T[:3, :3] = self.d.site_xmat[i].reshape(3, 3)
            T[:3, 3] = self.d.site_xpos[i]
            out[s] = T
        return out

    def ik(self, side, T, q0, joints_of_arm, tol_pos=1e-5, tol_ang=1e-4, iters=200, damping=1e-3, margin=0.0,
           w_rot=0.3):
        """Solve the arm's joints (names `joints_of_arm`) for tool pose T; other joints stay at q0's values."""
        mj = self.mj
        idx = [self.joints.index(j) for j in joints_of_arm]
        dofs = self.dadr[idx]
        lo = self.lo[idx] + margin
        hi = self.hi[idx] - margin
        q = np.array(q0, float).copy()
        q[idx] = np.minimum(np.maximum(q[idx], lo), hi)
        sid = self.site[side]
        perr = aerr = 1e9
        for _ in range(iters):
            self.set_q(q)
            p = self.d.site_xpos[sid].copy()
            R = self.d.site_xmat[sid].reshape(3, 3).copy()
            ep = T[:3, 3] - p
            er = R @ _rotvec(R.T @ T[:3, :3])
            perr = float(np.linalg.norm(ep))
            aerr = float(np.linalg.norm(er))
            if perr < tol_pos and aerr < tol_ang:
                break
            mj.mj_comPos(self.m, self.d)
            mj.mj_jacSite(self.m, self.d, self.jac_p, self.jac_r, sid)
            J = np.vstack([self.jac_p[:, dofs], w_rot * self.jac_r[:, dofs]])
            e = np.r_[ep, w_rot * er]
            JJ = J @ J.T + damping * np.eye(6)
            dq = J.T @ np.linalg.solve(JJ, e)
            nrm = float(np.max(np.abs(dq)))
            if nrm > 0.3:
                dq *= 0.3 / nrm
            q[idx] = np.minimum(np.maximum(q[idx] + dq, lo), hi)
        return q, perr, aerr

    def jacobian(self, side, q, joints_of_arm):
        """(Jp, Jr) 3 x n of the tool site at q over the arm's joints."""
        idx = [self.joints.index(j) for j in joints_of_arm]
        self.set_q(q)
        self.mj.mj_comPos(self.m, self.d)
        self.mj.mj_jacSite(self.m, self.d, self.jac_p, self.jac_r, self.site[side])
        dofs = self.dadr[idx]
        return self.jac_p[:, dofs].copy(), self.jac_r[:, dofs].copy()

    def gravity(self, q):
        mj = self.mj
        self.d.qpos[:] = self.m.qpos0
        self.d.qpos[self.qadr] = q
        self.d.qvel[:] = 0.0
        mj.mj_kinematics(self.m, self.d)
        mj.mj_comPos(self.m, self.d)
        mj.mj_crb(self.m, self.d)
        mj.mj_rne(self.m, self.d, 0, self.d.qfrc_bias)
        return self.d.qfrc_bias[self.dadr].copy()

    def contacts(self, q):
        mj = self.mj
        self.set_q(q)
        mj.mj_collision(self.m, self.d)
        return [(int(self.d.contact[i].geom1), int(self.d.contact[i].geom2), float(self.d.contact[i].dist))
                for i in range(self.d.ncon)]


def pose_error(T1, T2):
    """(position error m, angle error rad) between two 4x4 poses."""
    return float(np.linalg.norm(T1[:3, 3] - T2[:3, 3])), angle_between(T1[:3, :3], T2[:3, :3])
