"""Single live cell bound to the commissioned API. The supervisor owns charging and freezing."""
import math
from episode_adapter import LiveCell


class GradedBoundary:
    def __init__(self, start_process, scene, settings):
        self.start_process = start_process
        self.scene = scene
        self.settings = settings
        self.failed = self.done = self.settled = self.privileged = False
        self.sim_time = self.credit = 0.0
        self.step_calls = self.pictures = 0
        self.inner = self.done_reason = None

    def activate(self):
        if self.inner is not None or self.done:
            raise RuntimeError("already charged")
        try:
            self.inner = LiveCell(self.start_process())
            self.inner.reset_once(self.scene, self.settings)
            self._update()
        except Exception:
            self._fail()

    def _fail(self):
        self.failed = self.done = True
        self.done_reason = "cell_error"

    def _update(self):
        self.step_calls = self.inner.steps
        self.pictures += len(self.inner.last.get("images", {}))
        remaining = float(self.inner.last["time_left"])
        self.sim_time = self.settings["sim_cap_s"] - remaining
        if not math.isfinite(self.sim_time) or self.sim_time < 0:
            raise RuntimeError("invalid simulated time")
        if self.inner.ended:
            self._end("done")

    def _end(self, reason):
        if self.done:
            return
        self.done = True
        self.done_reason = reason
        try:
            self.credit = self.inner.finish_for_record()
            self.settled = True
        except Exception:
            self._fail()

    def summary(self):
        if not self.done and self.inner is not None:
            try:
                score = self.inner.process.request({"cmd": "score"}, timeout=120.0)["score"]["credit"]
                if type(score) not in (int, float) or not 0 <= score <= 1:
                    raise RuntimeError("invalid cell credit")
                self.credit = score
            except Exception:
                self._fail()
        return {"credit": self.credit, "settled": self.settled, "task_error": self.failed}

    def handle(self, method, params):
        if self.failed:
            return {"error": "internal"}
        if self.inner is None or self.done:
            return {"error": "episode_over"}
        if not isinstance(params, dict):
            return {"error": "bad_params"}
        if method == "observe" and not params:
            return {"obs": self.inner.last}
        if method == "finish" and not params:
            self._end("finish")
            return {"error": "internal"} if self.failed else {"ok": True, "ended": True}
        try:
            if self.privileged and method == "truth" and not params:
                reply = self.inner.process.request({"cmd": method}, timeout=120.0)
                return {method: reply[method]}
            if method == "step" and set(params) == {"action"}:
                try:
                    obs = self.inner.step(params["action"])
                except ValueError as exc:
                    if str(exc) != "invalid action":
                        raise
                    return {"error": "bad_params"}
                self._update()
                return {"error": "internal"} if self.failed else {"obs": obs}
            return {"error": "bad_params"}
        except Exception:
            self._fail()
            return {"error": "internal"}

    def release(self):
        if self.inner is not None:
            self.inner.process.close()
            self.inner = None
