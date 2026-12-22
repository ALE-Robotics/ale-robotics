"""The robot's joint drives at the station: what a drive frame does to the joint, and what the drives report.

``BankDrives``: the true drive bank of the works (``msplant.drive.DriveBank``, from the bundle's drive file),
evaluated before every physics step: frames clipped to the frame format's ranges and coded, the module's own sense
and encoder zero, its delivered-torque scale and offset, the speed-torque envelope and the peak, the thermal estimate
and the overspeed limit (a tripped module goes limp and the shift in progress ends with a protection event). Frames
and readings are in the module's own sense and zero, coded as the module codes them.

Interface (``drives.make(cell)``; a ``RobotInfo.drives_factory`` replaces the bank for tooling):
    reset(q_park)              every module holding the park posture with its hold gains
    write(frames)              the tick's frames (bundle joint order, command coordinates)
    substep(model, data)       before each physics step: [] or the indices of modules that tripped now
    hold(q) -> Frames           frames that hold the joint posture q (joint coordinates) with the hold gains
    command_of(q) -> array      joint positions in command coordinates
    position_reading(data)     the drives' own position readings (command coordinates)
    readings(data, noise) -> (q, dq, tau)   what the drives report (command coordinates)
    torque_limit, hold_kp, hold_kd           per joint
"""

from __future__ import annotations

import numpy as np

__all__ = ["make", "BankDrives"]


class BankDrives(object):
    kind = "bank"

    def __init__(self, cell, robot_json, drive_json, hold):
        from .robotbundle import BundleError
        try:
            from msplant import drive as _drive
        except ImportError as e:  # the works install both packages
            raise BundleError("the bundle's drive file needs the works' drive model (msplant.drive): %s" % e)
        info = cell.robot_info
        default_bits = getattr(_drive, "BITS", None) or {}
        wire = {"p": "p", "v": "v", "kp": "kp", "kd": "kd", "tau": "t"}
        for k in ("left", "right"):
            for j, mod in zip(info.arms[k].joints, info.arms[k].modules):
                dbits = dict(default_bits, **((drive_json["joints"][j].get("frame_bits")) or {}))
                for f, b in mod["bits"].items():
                    if wire[f] in dbits and int(dbits[wire[f]]) != int(b):
                        raise BundleError("robot.json: joint %s codes %s in %d bits, its drive in %d"
                                          % (j, f, b, dbits[wire[f]]))
        self.cell = cell
        try:
            self.bank = _drive.DriveBank(cell.model, robot_json, drive_json)
        except (KeyError, TypeError, ValueError) as e:
            raise BundleError("the drive file does not fit the bundle: %s" % e)
        names = list(cell.joint_names)
        self.idx = np.array([self.bank.joints.index(j) for j in names], int)     # station order -> bank order
        self.names = names
        self.torque_limit = self.bank.peak[self.idx].copy()
        self.hold_kp = float(hold["kp"]) * self.bank.KPM[self.idx]
        self.hold_kd = float(hold["kd"]) * self.bank.KDM[self.idx]
        self.tripped_names = []

    def reset(self, q_park):
        self.bank.reset()
        self.tripped_names = []
        self.write(self.hold(q_park))

    def write(self, f):
        fr = {}
        for i, j in enumerate(self.names):
            fr[j] = {"p": float(f.p[i]), "v": float(f.v[i]), "kp": float(f.kp[i]), "kd": float(f.kd[i]),
                     "t": float(f.tau[i])}
        self.bank.set_frames(fr)

    def substep(self, m, d):
        new = self.bank.apply(m, d)
        if len(new):
            self.tripped_names += [self.bank.joints[int(k)] for k in new]
        return list(new)

    def hold(self, q):
        from .cell import Frames
        p = self.command_of(q)
        z = np.zeros(len(p))
        return Frames(p, z.copy(), self.hold_kp.copy(), self.hold_kd.copy(), z.copy())

    def command_of(self, q):
        """Module coordinates (the module's sense and encoder zero) of joint positions q."""
        b, ix = self.bank, self.idx
        return b.s[ix] * (np.asarray(q, float) - b.delta[ix])

    def joint_of(self, p):
        """Joint positions of module-coordinate positions p (the inverse of ``command_of``)."""
        b, ix = self.bank, self.idx
        return np.asarray(p, float) / b.s[ix] + b.delta[ix]

    def position_reading(self, d):
        return self.bank.read_position(d)[self.idx]

    def readings(self, d, noise_fn=None):
        b, ix = self.bank, self.idx
        q = b.read_position(d)[ix]
        qd = b.read_speed(d)[ix]
        n = np.zeros(b.n)
        if noise_fn is not None:
            n[ix] = noise_fn(np.zeros(len(ix)))
        tau = b.read_torque(n)[ix]
        return q, qd, tau


def make(cell):
    info = cell.robot_info
    if info.drives_factory is not None:
        return info.drives_factory(cell)
    return BankDrives(cell, info.descriptor, info.drive_json, info.protective_hold)
