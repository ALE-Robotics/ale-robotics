"""Authoritative single-episode curtain session shared by the live graded service and verifier replay."""

from contextlib import ExitStack
import hashlib
import json
import math
import os
import sys

import mujoco
import numpy as np

from eval_scene import EvalCurtainScene, encode_observation

PUBLIC_METHODS = ("observe", "act", "finish")
RECORDED = ("act",)
CALL_BYTES = 16384
LOG_BYTES = 33554432  # 32 MiB (~1.8 MiB for 7200 steps of 20 floats)


def encode(obj):
    return json.dumps(obj, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _check_action(env, value):
    if not isinstance(value, (list, tuple)) or len(value) != 20:
        raise ValueError("action must be a list of exactly 20 finite numbers")
    arr = []
    for x in value:
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            raise ValueError("action entries must be finite numbers")
        fx = float(x)
        if not math.isfinite(fx):
            raise ValueError("action entries must be finite numbers")
        arr.append(fx)
    return env.clip_action(arr).tolist()


class CurtainSession:
    """One hidden curtain installation episode, with optional EGL RGBD cameras and settling."""

    def __init__(self, config, layout, *, render=True):
        self.cfg = dict(config or {})
        self.layout = dict(layout)
        self.max_steps = int(self.cfg.get("max_steps", 7200))
        self.settle_steps = int(self.cfg.get("settle_steps", 40))
        self.env = EvalCurtainScene(self.layout, robot=True)
        self.privileged = False
        self.step_count = 0
        self.frames_used = 0
        self.done = False
        self.done_reason = None
        self.aborted = False
        self.abort_reason = None
        self.final = None
        self._stack = None
        self._capture = None
        self._render = bool(render)
        self._state_buf = np.empty(
            mujoco.mj_stateSize(self.env.model, mujoco.mjtState.mjSTATE_FULLPHYSICS),
            dtype=np.float64,
        )

    def _ensure_capture(self):
        if self._capture is None:
            self._stack = ExitStack()
            self._capture = self._stack.enter_context(
                self.env.rgbd_cameras(privileged=self.privileged)
            )
        return self._capture

    def observe(self):
        cap = self._ensure_capture()
        raw = cap()
        self.frames_used += 4
        return encode_observation(raw)

    def state_sha256(self):
        mujoco.mj_getState(
            self.env.model, self.env.data, self._state_buf, mujoco.mjtState.mjSTATE_FULLPHYSICS
        )
        return hashlib.sha256(self._state_buf.tobytes()).hexdigest()

    def apply_step(self, action_value, *, render_obs=True):
        action = _check_action(self.env, action_value)
        try:
            self.env.apply_action(action)
        except RuntimeError as exc:
            self.aborted = True
            self.abort_reason = "simulation warning under controller action: %s" % exc
            self.done = True
            self.done_reason = "sim_warning"
            return action, None
        self.step_count += 1
        if self.step_count >= self.max_steps:
            self.done = True
            self.done_reason = "step_limit"
        obs = self.observe() if (render_obs and self._render) else None
        return action, obs

    def finalize(self):
        if self.final is not None:
            return self.final
        if self.aborted:
            self.final = {
                "score": 0.0,
                "threading_score": 0.0,
                "installation_score": 0.0,
                "correct_eyelets": [],
                "rod_on_both_brackets": False,
                "installed": False,
                "aborted": self.abort_reason or "aborted",
            }
            return self.final
        try:
            self.env.settle(steps=self.settle_steps)
        except RuntimeError as exc:
            self.aborted = True
            self.abort_reason = "simulation warning during settling: %s" % exc
            self.final = {
                "score": 0.0,
                "threading_score": 0.0,
                "installation_score": 0.0,
                "correct_eyelets": [],
                "rod_on_both_brackets": False,
                "installed": False,
                "aborted": self.abort_reason,
            }
            return self.final
        self.final = self.env.measure()
        return self.final

    def close(self):
        if self._stack is not None:
            try:
                self._stack.close()
            except Exception:
                pass
            self._stack = None
            self._capture = None
        if self.env is not None:
            self.env.close()
            self.env = None


def fresh(config, layout, *, render=True):
    return CurtainSession(config, layout, render=render)


def close(session):
    if session is not None:
        session.close()


def apply(session, method, params):
    if method == "observe":
        if params:
            return {"error": "bad_params"}, None
        return {"t": session.step_count, "obs": session.observe(), "ended": session.done}, None
    if method == "act":
        if not isinstance(params, dict) or set(params) != {"action"}:
            return {"error": "bad_params"}, None
        try:
            action, obs = session.apply_step(params["action"], render_obs=True)
        except ValueError as exc:
            return {"error": "bad_params", "detail": str(exc)}, None
        entry = {"method": "act", "action": action, "state_sha256": session.state_sha256()}
        if session.aborted:
            return {"t": session.step_count, "ended": True, "aborted": session.abort_reason}, entry
        return {"t": session.step_count, "obs": obs, "ended": session.done}, entry
    if method == "finish":
        if params:
            return {"error": "bad_params"}, None
        session.done = True
        session.done_reason = "finish"
        return {"ok": True, "ended": True, "steps": session.step_count}, None
    return {"error": "forbidden"}, None


def score_of(final):
    if not isinstance(final, dict):
        return 0.0
    return float(final.get("score", 0.0))


def replay(session, entries):
    count = 0
    for item in entries:
        if item.get("method") != "act":
            raise ValueError("unexpected recorded method %r" % (item.get("method"),))
        session.apply_step(item["action"], render_obs=False)
        count += 1
        if session.done:
            break
    final = session.finalize()
    return score_of(final), count, final
