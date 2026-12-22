"""The conveyor as installed, as the reference reads it: the privileged state's station (``get_state_privileged()``,
key ``"station"``), read once when a shift's routine starts. Every place of the conveyor the routine uses comes from
here; nothing of it is taken from the station's drawing.

The four reads:
  the belt's height            station["belt"]["top_z"]
  the centre line              station["belt"]["centre"] and ["travel"] (the line through the centre along the travel)
  the scan line                station["lines"]["scan"]["point"] and ["normal"] (upstream: (p - point) . normal < 0)
  the direction of travel      station["belt"]["travel"]

The routine works in the belt's frame U: the station frame S turned about the vertical so that its second axis lies
along the travel (columns of ``B``: across the belt, along the travel, up; U is S itself when the conveyor stands as
drawn). A point or a direction of S is ``to_u(v) = B^T v`` in U and ``to_s(u) = B u`` back.
"""

import math

import numpy as np


class ConveyorError(RuntimeError):
    """The privileged state carries no installed station, or one the routine cannot read."""


def installed_station(server):
    """The installed station of the cell `server` (its privileged state's ``station``)."""
    try:
        st = server.get_state_privileged()["station"]
    except (AttributeError, KeyError, TypeError) as e:
        raise ConveyorError("the cell's privileged state has no installed station: %s" % e)
    if not isinstance(st, dict):
        raise ConveyorError("the cell's privileged state has no installed station")
    return st


class Conveyor:
    """The installed conveyor's belt and scan line (see the module text)."""

    # the keys read, by path (a test walks the routine's sources of geometry against this list)
    READS = (("belt", "top_z"), ("belt", "centre"), ("belt", "travel"), ("lines", "scan", "point"),
             ("lines", "scan", "normal"))

    def __init__(self, station):
        try:
            b = station["belt"]
            sc = station["lines"]["scan"]
            travel = np.array([float(v) for v in b["travel"]], float)
            centre = np.array([float(v) for v in b["centre"]], float)
            self.top_z = float(b["top_z"])
            self.scan_point = np.array([float(v) for v in sc["point"]], float)
            self.scan_normal = np.array([float(v) for v in sc["normal"]], float)
        except (KeyError, TypeError, ValueError) as e:
            raise ConveyorError("the installed station cannot be read: %r" % (e,))
        if travel.shape != (3,) or centre.shape != (3,) or self.scan_point.shape != (3,):
            raise ConveyorError("the installed station's belt or scan line is not a point or direction of S")
        travel[2] = 0.0
        n = float(np.linalg.norm(travel))
        if not (n > 0.5 and math.isfinite(n)):
            raise ConveyorError("the installed belt's travel is not a direction")
        if n != 1.0:
            travel = travel / n
        self.travel = travel
        tx, ty = float(travel[0]), float(travel[1])
        # columns: across the belt (travel x up), along the travel, up
        self.B = np.array([[ty, tx, 0.0], [-tx, ty, 0.0], [0.0, 0.0, 1.0]])
        self.as_drawn = bool(tx == 0.0 and ty == 1.0)   # U is S: points and directions are passed on unchanged
        self.centre = centre
        self.heading = math.atan2(-tx, ty)              # the travel's turn about the vertical from S's y axis
        self.x_c = float(self.to_u(centre)[0])          # the centre line in U: u_x = x_c at every u_y

    @classmethod
    def of(cls, server):
        return cls(installed_station(server))

    def to_u(self, v):
        """A point or a direction of S in the belt's frame U."""
        v = np.array(v, float)
        return v if self.as_drawn else self.B.T @ v

    def to_s(self, u):
        """A point or a direction of U in S."""
        u = np.array(u, float)
        return u if self.as_drawn else self.B @ u

    def rot_to_u(self, R):
        """A rotation (S) as seen in U."""
        R = np.array(R, float)
        return R if self.as_drawn else self.B.T @ R

    def centre_x(self, y):
        """The x (S) of the belt's centre line where it crosses y (S)."""
        t = self.travel
        return float(self.centre[0] + (float(y) - self.centre[1]) * t[0] / t[1])

    def upstream_of_scan(self, p):
        """Whether the point p (S) is still upstream of the scan line."""
        return float((np.asarray(p, float) - self.scan_point) @ self.scan_normal) < 0.0

    def summary(self):
        return {"top_z": round(self.top_z, 6), "x_c_u": round(self.x_c, 6),
                "heading_deg": round(math.degrees(self.heading), 6),
                "scan_point": [round(float(v), 6) for v in self.scan_point]}
