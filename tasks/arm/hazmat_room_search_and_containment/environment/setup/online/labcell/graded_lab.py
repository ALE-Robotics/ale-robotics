"""Single live scene using the same step and action grammar as the program grader."""
import math
import os

from arm_model import CONTROL_DT
from lab_sim import LabEnv

N_JOINTS = 7
VERSION = "labcell/1"


def canonical(action):
    """An action as the fixed-length list the lock compares and the simulator applies: seven
    finite joint targets, the cart's three velocities (zero when left out), the latch and
    the look commands. Anything else is a protocol error."""
    try:
        q = action["q"]
        base = action.get("base", [0.0, 0.0, 0.0])
        latch = action["latch"]
        look = action.get("look", 0)
        if not isinstance(q, list) or not isinstance(base, list) or len(q) != N_JOINTS or len(base) != 3:
            raise ValueError
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in q + base + [latch, look]):
            raise ValueError
        if latch not in (0, 1) or look not in (0, 1):
            raise ValueError
        q = [float(v) for v in q]
        base = [float(v) for v in base]
    except (TypeError, ValueError, KeyError, OverflowError, AttributeError):
        raise ValueError("malformed action")
    return q + base + [float(latch), float(look)]


class LiveLab:
    def __init__(self, seed):
        self.seed = seed
        self.env = self.obs = None
        self.privileged = self.done = self.failed = False
        self.step_calls = self.pictures = 0
        self.done_reason = None
        self.sim_time = 0.0

    def activate(self):
        if os.geteuid() == 0 or self.done or self.env is not None:
            raise RuntimeError("invalid lab activation")
        self.env = LabEnv()
        self.obs = self.env.reset(self.seed)

    def release(self):
        self.obs = None
        self.env = None

    def summary(self):
        return {"contained": self.done_reason == "contained" and not self.failed,
                "done_reason": self.done_reason, "pictures": self.pictures}

    def _end(self, reason):
        if not self.done:
            self.done_reason = reason
            self.done = True

    def _view(self):
        obs = self.obs
        if self.privileged:
            obs = dict(obs, truth={"vessel_class": list(self.env.ep["hidden"]["vessel_class"])})
        return {"observation": obs, "t": self.step_calls, "ended": self.done}

    def handle(self, method, params):
        if not isinstance(params, dict):
            return {"error": "bad_params"}
        if method == "finish" and not params:
            self._end("finish")
            return {"ok": True, "sim_time": self.sim_time, "ended": True}
        if method == "observe" and not params:
            return self._view()
        if method != "step" or set(params) != {"action"}:
            return {"error": "bad_params"}
        try:
            a = canonical(params["action"])
        except ValueError:
            return {"error": "bad_action"}
        try:
            self.obs, ended = self.env.step({"q": a[:N_JOINTS], "base": a[N_JOINTS:N_JOINTS + 3],
                                             "latch": int(a[N_JOINTS + 3]), "look": int(a[N_JOINTS + 4])})
            self.step_calls += 1
            self.sim_time = self.step_calls * CONTROL_DT
            self.pictures += int(self.obs["camera"] is not None)
            if ended:
                self._end((self.env.outcome or "spilled:countdown").partition(":")[0])
            return self._view()
        except Exception:
            self.failed = True
            self._end("cell_error")
            return {"error": "internal"}
