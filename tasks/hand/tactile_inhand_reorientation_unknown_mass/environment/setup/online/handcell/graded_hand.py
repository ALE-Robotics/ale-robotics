
"""Play one reorientation on the same model and wire as the program grader."""
import math
import os

import numpy as np

from inhandcell import cell as cellmod
from inhandcell import config as cellconfig
from inhandcell import sampling, wire

VERSION = "reorientation/1"
LEAP_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "leap_hand")


def fail(message):
    raise RuntimeError(message)


def check_image(obs, cfg):
    """A missing render is a cell fault. Only judge contrast at the fixed reset view."""
    cam = cfg["camera"]
    frame = obs["camera"]
    if obs["t"] % cam["every_ticks"]:
        if frame is not None:
            fail("unexpected wrist camera timing")
        return
    if (not isinstance(frame, np.ndarray) or frame.dtype != np.uint8
            or frame.shape != (cam["height"], cam["width"], 3)):
        fail("missing or invalid wrist camera frame")
    if obs["t"] == 0 and np.all(frame == frame[0, 0]):
        fail("the wrist camera did not render the hand at reset")


def start_cell(item, cfg):
    """No controller input is involved in constructing the cell or capturing the first frame."""
    try:
        episode = sampling.episode_from_seed(int(item["seed"]), cfg, forced_shape=item["shape"])
        cell = cellmod.Cell(episode, sampling.hand_nuisance(cfg["hand_seed"]), cfg, leap_dir=LEAP_DIR)
        obs = cell.reset()
        check_image(obs, cfg)
        return cell, obs
    except Exception as exc:  # noqa: BLE001 - a broken cell invalidates the entire measurement
        fail("cell initialization failed ({})".format(type(exc).__name__))


def step_cell(cell, action, cfg):
    """Keep protocol failures separate from an internal sensor or physics failure."""
    try:
        obs, done, info = cell.step(action)
        check_image(obs, cfg)
        return obs, done, info
    except cellmod.ActionError:
        raise
    except Exception as exc:  # noqa: BLE001 - do not attribute a simulator error to a controller
        fail("cell step failed ({})".format(type(exc).__name__))


def check_action(action):
    try:
        q = action.get("q") if isinstance(action, dict) else None
        if (not isinstance(q, list) or len(q) != 16
                or not all(type(v) in (int, float) and math.isfinite(v) for v in q)
                or not isinstance(action.get("hold", False), bool)):
            raise ValueError("expected 16 finite numbers and an optional boolean hold")
        return action
    except (TypeError, ValueError, OverflowError):
        return None


class LiveHand:
    def __init__(self, seed, shape):
        self.cfg = dict(cellconfig.DEFAULT_CONFIG)
        self._pending = dict(seed=seed, shape=shape)
        self.env = self.obs = None
        self.privileged = self.done = self.failed = False
        self.step_calls = 0
        self.pictures = 0
        self.done_reason = None
        self.sim_time = 0.0

    def activate(self):
        """Create physics and the first observation only after the start is durable."""
        if os.geteuid() == 0 or self.done or self.env is not None or self._pending is None:
            raise RuntimeError("invalid cell activation")
        item, self._pending = self._pending, None
        self.env, self.obs = start_cell(item, self.cfg)
        self.pictures = int(self.obs["camera"] is not None)

    def release(self):
        if self.env is not None:
            self.env.close()
        self.obs = None
        self.env = None

    def summary(self):
        # Interrupted trials keep completed target credits and zero every remaining target.
        if self.env is None:
            return {"score": 0.0, "resolved": 0, "credits": [0.0] * int(self.cfg["targets"])}
        earned = [float(r.get("credit") or 0.0) for r in self.env.results]
        total = int(self.cfg["targets"])
        if self.env.done:
            value = float(self.env.episode_score())
            if len(earned) != total or abs(value - sum(earned) / total) > 1e-12:
                self.failed = True
        else:
            value = sum(earned) / total
        if not 0 <= value <= 1 or any(not 0 <= x <= 1 for x in earned):
            self.failed = True
        return {"score": 0.0 if self.failed else value, "resolved": len(earned),
                "credits": earned + [0.0] * max(0, total - len(earned))}

    def _end(self, reason):
        if not self.done:
            self.done_reason = reason
            self.done = True

    def _view(self):
        obs = wire.obs_to_json(self.obs)
        if self.privileged:
            obs["_gt"] = self.env.ground_truth()
        return {"observation": obs, "t": int(self.obs["t"]), "ended": self.done}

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
        a = check_action(params["action"])
        if a is None:
            return {"error": "bad_action"}
        try:
            if self.step_calls >= 6000:
                raise RuntimeError("control step limit exceeded")
            self.obs, ended, info = step_cell(self.env, a, self.cfg)
            self.step_calls += 1
            self.sim_time = self.step_calls / self.cfg["control_hz"]
            self.pictures += int(self.obs["camera"] is not None)
            if ended:
                self._end(self.env.ending or info.get("ending") or "finished")
            return self._view()
        except Exception:
            self.failed = True
            self._end("cell_error")
            return {"error": "internal"}
