"""robotic_arm_full_assembly_so101_panda: the graded episode's cell service runs every cell call on ONE thread.

The cell's cameras render through MuJoCo's Filament, which is bound to the thread that made it: a frame asked on
another thread aborts the worker (wait status 6), and the episode then ends with its last record (worker_restart). So
the service (environment/setup/online/service.py) builds the cell on the worker's main thread and answers every
request there; connection threads only read requests, hand them over and write the replies.

Runs the service's own Service class (the module is imported from its path; it imports only the standard library at
module level) behind a real unix socket, with a stand-in for the cell that records the thread of every call made into
it and fails a frame asked on another thread than its first frame's, and a stand-in for the root supervisor's freeze.
The service's serve() runs on a thread of the test that also builds the cell, as the worker's main thread does. No
Docker, no MuJoCo.
"""
import hashlib
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

import pytest

sys.dont_write_bytecode = True                 # no __pycache__ beside the task's service

SERVICE = (Path(__file__).resolve().parents[1]
           / "tasks/arm/robotic_arm_full_assembly_so101_panda/environment/setup/online/service.py")
TOKEN = "test-oracle-token"
_KEEP = []                                     # listeners and services stay open: their daemon threads stay idle


def _module():
    spec = importlib.util.spec_from_file_location("so101_graded_service_under_test", SERVICE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


S = _module()


class _Tracker:
    def __init__(self, cell):
        self.cell = cell
        self.mates = [{"id": "m1", "weight": 1.5}, {"id": "m2", "weight": 1.0}]

    def record(self):
        self.cell._note("tracker.record")
        return [{"id": "m1", "kind": "horn_mate", "achieved": self.cell.fastened, "fastened": self.cell.fastened},
                {"id": "m2", "kind": "servo_seat", "achieved": False, "fastened": False}]


class StubCell:
    """The cell's surface the service uses (FullArmInfoServer's), each call recorded with its thread; a camera frame asked
    on another thread than the first frame's is a failure, as the cell's Filament renderer would abort there."""

    def __init__(self, calls, privileged):
        self.calls_log = calls
        self.privileged = bool(privileged)
        self.done, self.done_reason = False, None
        self.data = types.SimpleNamespace(time=0.0)
        self.step_calls = self.tick_count = self.frames_used = 0
        self.wall_start, self.wall_used = None, 0.0
        self.fastened = False
        self.tracker = _Tracker(self)
        self.sm = types.SimpleNamespace(state={})
        self.data.qpos = [0.0]
        self.model = types.SimpleNamespace(jnt_qposadr=[0], joint=lambda name: types.SimpleNamespace(id=0))
        self.meta = {"servos": ["shoulder_pan"]}
        self.scope_ids = ["m1", "m2"]
        self.fa = types.SimpleNamespace(lowest_point=lambda: 0.05)
        self.violations, self.illegal_calls, self.calls = [], 0, {}
        self._lost, self._dropped, self.dmg = set(), set(), {}
        self.frames_by_camera, self.render_wall_s, self.renderer = {}, 0.0, "filament"
        self.render_thread = None
        self.render_faults = []
        self._note("build")

    def _note(self, what):
        self.calls_log.append((threading.get_ident(), what))

    def handle(self, method, params):
        self._note("handle:" + method)
        self.calls[method] = self.calls.get(method, 0) + 1
        if method == "get_camera":
            if self.render_thread is None:
                self.render_thread = threading.get_ident()
            elif self.render_thread != threading.get_ident():
                self.render_faults.append(method)
            name = params.get("name", "top")
            self.frames_used += 1
            self.frames_by_camera[name] = self.frames_by_camera.get(name, 0) + 1
            return {"ok": True, "camera": name, "frame_index": self.frames_used - 1, "rgb_png_b64": ""}
        if method == "step":
            n = int(params.get("n", 1))
            self.step_calls += 1
            self.tick_count += n
            self.data.time += 0.01 * n
            self.fastened = self.tick_count >= 20
            return {"sim_time": self.data.time, "done": False, "events": []}
        if method == "finish":
            self._end("finish")
            return {"ok": True, "sim_time": self.data.time}
        if method == "reference_assemble":
            return {"error": "forbidden"} if not self.privileged else {"ok": True}
        return {"sim_time": self.data.time}

    def damage_summary(self):
        self._note("damage_summary")
        return {"no_damage": True}

    def _end(self, reason):
        self._note("_end")
        if not self.done:
            self.done, self.done_reason = True, reason

    def _close_session(self):
        self._note("_close_session")
        if self.render_thread is not None and self.render_thread != threading.get_ident():
            self.render_faults.append("_close_session")

    def finalize(self, functional_rng=None):
        self._note("finalize")
        self._close_session()
        if not self.done:
            self._end("solve_returned")
        return dict(S.live_summary(self), seed=0)


def _supervisor(chan):
    """The root supervisor's side of the freeze channel: one `freeze`, one answer."""
    buf = b""
    while not buf.endswith(b"\n"):
        chunk = chan.recv(4096)
        if not chunk:
            return
        buf += chunk
    chan.sendall((json.dumps({"status": "ok", "files": 2, "bytes": 966, "sha256": "0" * 64, "skipped": 0}) + "\n")
                 .encode())


def _service(tmp, graded_s=10800.0, oracle=False):
    """A service behind a unix socket in `tmp`; returns (socket path, box) once its cell thread serves. box: the cell
    thread's ident, the recorded calls, the cells built, the service."""
    state_dir = os.path.join(tmp, "state")
    os.makedirs(state_dir)
    sock_path = os.path.join(tmp, "cell.sock")
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(sock_path)
    listener.listen(8)
    sup, worker_end = socket.socketpair()
    threading.Thread(target=_supervisor, args=(sup,), daemon=True).start()
    cfg = dict(S.DEFAULTS, task="robotic_arm_full_assembly_so101_panda", state_dir=state_dir, prep_s=3600.0,
               graded_s=graded_s, idle_timeout_s=30.0, send_timeout_s=30.0, freeze_timeout_s=30.0,
               trace_every_s=300.0)
    state = {"service_start": time.time(), "started": False}
    state_path = os.path.join(state_dir, "state.json")
    S.atomic_write_json(state_path, state)
    meta = {"episode": "graded-01", "seed_sha256": "0" * 64,
            "oracle_token_sha256": hashlib.sha256(TOKEN.encode()).hexdigest() if oracle else None}
    box = {"calls": [], "cells": []}
    ready = threading.Event()

    def main_thread():
        def build(privileged):
            cell = StubCell(box["calls"], privileged)
            box["cells"].append(cell)
            return cell, None

        server, trace = build(False)
        log = S.Log(os.path.join(state_dir, "service.log"), 1 << 24)
        reqlog = S.Log(os.path.join(state_dir, "requests.jsonl"), 1 << 24)
        svc = S.Service(cfg, log, reqlog, state, state_path, os.path.join(state_dir, "record.json"), server=server,
                        trace=trace, build=build, meta=meta, freeze_chan=worker_end)
        box.update(ident=threading.get_ident(), svc=svc)
        ready.set()
        svc.serve(listener)

    threading.Thread(target=main_thread, name="worker-main", daemon=True).start()
    assert ready.wait(10.0)
    _KEEP.append((listener, sup, worker_end, box))
    return sock_path, box


class _Client:
    def __init__(self, path):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(20.0)
        self.sock.connect(path)
        self.f = self.sock.makefile("rb")
        self.greeting = json.loads(self.f.readline())
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        self.sock.sendall((json.dumps({"id": self.n, "method": method, "params": params}) + "\n").encode())
        reply = json.loads(self.f.readline())
        assert reply.get("id") == self.n
        return reply

    def close(self):
        self.f.close()
        self.sock.close()


def _connect(path):
    """A new connection once the previous one is let go (the service admits one client at a time)."""
    for _ in range(100):
        c = _Client(path)
        if c.greeting.get("error") != "busy":
            return c
        c.close()
        time.sleep(0.02)
    raise AssertionError("the service stayed busy")


def _cell_threads(box):
    return {ident for ident, _ in box["calls"]}


def test_every_cell_call_runs_on_the_thread_that_built_the_cell_across_ten_connections():
    tmp = tempfile.mkdtemp(prefix="oa1t-")
    path, box = _service(tmp)
    c = _connect(path)
    assert c.call("get_camera", name="top")["error"] == "not_started"     # nothing of the episode before the start
    assert [w for _, w in box["calls"] if w.startswith("handle:")] == []
    started = c.call("start")
    assert started["result"]["started"] is True and started["result"]["program_frozen"]["status"] == "ok"
    c.close()
    for k in range(10):                        # ten connections in a row, each asking both cameras
        c = _connect(path)
        for cam in ("top", "wrist"):
            assert c.call("get_camera", name=cam)["result"]["ok"] is True
            assert "result" in c.call("step", n=5)
        assert c.call("status")["result"]["camera_frames"] == 2 * (k + 1)
        c.close()
    c = _connect(path)
    assert c.call("finish")["result"]["ok"] is True
    assert c.call("status")["result"]["end_reason"] == "finish"
    c.close()
    cell = box["cells"][0]
    assert cell.render_faults == []
    assert _cell_threads(box) == {box["ident"]}, "a cell call ran on another thread than the cell's"
    whats = [w for _, w in box["calls"]]
    assert whats.count("handle:get_camera") == 20 and "finalize" in whats and "tracker.record" in whats
    rec = json.loads(Path(tmp, "state", "record.json").read_text())
    assert rec["started"] is True and rec["ended"] is True and rec["end_reason"] == "finish"
    assert rec["snapshot_status"] == "ok" and rec["snapshot_at"] == "graded_start"
    log = [json.loads(line) for line in Path(tmp, "state", "service.log").read_text().splitlines()]
    assert {r["conn"] for r in log if r["kind"] == "connect"} == set(range(1, 13))
    assert not [r for r in log if r["kind"] in ("internal_error", "ticker_error", "cell_error")]


def test_the_one_client_rule_holds():
    tmp = tempfile.mkdtemp(prefix="oa1t-")
    path, box = _service(tmp)
    first = _connect(path)
    second = _Client(path)
    assert second.greeting.get("error") == "busy"
    second.close()
    assert first.call("status")["result"]["started"] is False
    first.close()


def test_the_privileged_rebuild_runs_on_the_cell_thread():
    tmp = tempfile.mkdtemp(prefix="oa1t-")
    path, box = _service(tmp, oracle=True)
    c = _connect(path)
    assert c.call("start", oracle_token=TOKEN)["result"]["started"] is True
    c.close()
    c = _connect(path)
    assert c.call("reference_assemble")["result"]["ok"] is True
    assert c.call("get_camera", name="top")["result"]["ok"] is True
    c.close()
    assert len(box["cells"]) == 2 and box["cells"][1].privileged is True
    assert _cell_threads(box) == {box["ident"]}


def test_the_graded_window_ends_the_episode_on_the_cell_thread():
    tmp = tempfile.mkdtemp(prefix="oa1t-")
    path, box = _service(tmp, graded_s=1.0)
    c = _connect(path)
    c.call("start")
    assert c.call("get_camera", name="top")["result"]["ok"] is True
    c.close()
    deadline = time.time() + 15.0
    rec = {}
    while time.time() < deadline:              # no request: the cell thread's own loop ends the episode
        p = Path(tmp, "state", "record.json")
        rec = json.loads(p.read_text()) if p.exists() else {}
        if rec.get("ended"):
            break
        time.sleep(0.1)
    assert rec.get("end_reason") == "graded_window"
    assert "finalize" in [w for _, w in box["calls"]]
    assert _cell_threads(box) == {box["ident"]}
    assert box["cells"][0].render_faults == []


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
