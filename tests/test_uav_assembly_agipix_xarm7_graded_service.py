"""uav_assembly_agipix_xarm7: the graded episode's workcell service runs every workcell call on ONE thread.

The workcell's cameras render the colour image through MuJoCo's Filament and the depth image through OSMesa; both are
bound to the thread that made them: a frame asked on another thread fails or aborts the worker, and the episode then
ends with its last record (worker_restart). So the service (environment/setup/online/service.py) builds the workcell
on the worker's main thread and answers every request there; connection threads only read requests, hand them over
and write the replies. An oracle start's privileged workcell is built there too, and every close of a camera session
(the episode's end, the start window's close, the workcell an oracle start replaces) runs there.

Runs the service's own Service class (the module is imported from its path; it imports only the standard library at
module level) behind a real unix socket, with a stand-in for the workcell server whose camera session holds a colour
and a depth context, each bound to the thread that opened it: every call is recorded with its thread, and a colour
frame, a depth frame or a close on another thread is a failure. A stand-in answers the root supervisor's freeze. The
service's serve() runs on a thread of the test that also builds the workcell, as the worker's main thread does. No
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
           / "tasks/uav/uav_assembly_agipix_xarm7/environment/setup/online/service.py")
TOKEN = "test-oracle-token"
_KEEP = []                                     # listeners and services stay open: their daemon threads stay idle


def _module():
    spec = importlib.util.spec_from_file_location("agipix_graded_service_under_test", SERVICE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


S = _module()


class RequestError(Exception):
    """server.RequestError: the workcell's own refusal of a request."""


class _Context:
    """A render context bound to the thread that made it (Filament's engine, an OSMesa context)."""

    def __init__(self, kind, faults):
        self.kind, self.faults = kind, faults
        self.thread = threading.get_ident()

    def use(self, what):
        if threading.get_ident() != self.thread:
            self.faults.append("%s %s on another thread" % (self.kind, what))


class StubSession:
    """rendering.CameraSession: the colour image through Filament, the depth image through OSMesa."""

    def __init__(self, faults):
        self.rgb = _Context("filament", faults)
        self.depth = _Context("osmesa", faults)

    def capture(self, name):
        self.rgb.use("frame")
        self.depth.use("frame")
        return {"camera": name}

    def close(self):
        self.rgb.use("close")
        self.depth.use("close")


class StubServer:
    """server.Server's surface the service uses, each call recorded with its thread."""

    def __init__(self, calls, faults, privileged):
        self.calls_log, self.faults = calls, faults
        self.privileged = bool(privileged)
        self.done = False
        self.frames = 0
        self.calls = {}
        self.session = None
        self.start = time.monotonic()
        self.nominal_layout = bool(privileged)
        self.fastened = False
        self.cell = types.SimpleNamespace(d=types.SimpleNamespace(time=0.0), frames=[], result=self._result)
        self._note("build")

    def _note(self, what):
        self.calls_log.append((threading.get_ident(), what))

    def _result(self):
        self._note("cell.result")
        return {"score": 1 / 23 if self.fastened else 0.0, "raw_score": 0.0, "achieved": ["m1"] if self.fastened else [],
                "states": {"m1": "LOCKED" if self.fastened else "FREE"}, "safety_ok": True,
                "sim_time_s": float(self.cell.d.time), "max_force_N": 0.0, "max_nonpad_robot_force_N": 0.0,
                "violations": []}

    def handle(self, request):
        op = request.get("op")
        self._note("handle:" + str(op))
        allowed = {"describe", "state", "control", "step", "camera", "finish"} | (
            {"reference_assemble"} if self.privileged else set())
        if op not in allowed:
            raise RequestError("Unsupported operation")
        self.calls[op] = self.calls.get(op, 0) + 1
        if op == "finish":
            self.done = True
            return {"time_s": self.cell.d.time, "done": True}
        if op == "step":
            n = request.get("ticks")
            self.cell.d.time += 0.002 * n
            self.fastened = self.cell.d.time >= 0.05
            return {"time_s": self.cell.d.time, "done": False}
        if op == "camera":
            if self.session is None:
                self.session = StubSession(self.faults)
            self.session.capture(request.get("name"))
            self.frames += 1
            return {"rgb_png": "", "depth_png": "", "camera": request.get("name"), "time_s": self.cell.d.time}
        return {"time_s": self.cell.d.time, "done": self.done}

    def close(self):
        self._note("close")
        if self.session is not None:
            self.session.close()
        self.session = None


def _supervisor(chan):
    """The root supervisor's side of the freeze channel: one `freeze`, one answer."""
    buf = b""
    while not buf.endswith(b"\n"):
        chunk = chan.recv(4096)
        if not chunk:
            return
        buf += chunk
    chan.sendall((json.dumps({"status": "ok", "files": 2, "bytes": 254, "sha256": "0" * 64, "skipped": 0}) + "\n")
                 .encode())


def _service(tmp, graded_s=10800.0, prep_s=3600.0, oracle=False):
    """A service behind a unix socket in `tmp`; returns (socket path, box) once its cell thread serves. box: the cell
    thread's ident, the recorded calls, the render faults, the servers built, the service."""
    state_dir = os.path.join(tmp, "state")
    os.makedirs(state_dir)
    sock_path = os.path.join(tmp, "cell.sock")
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(sock_path)
    listener.listen(8)
    sup, worker_end = socket.socketpair()
    threading.Thread(target=_supervisor, args=(sup,), daemon=True).start()
    cfg = dict(S.DEFAULTS, task="uav_assembly_agipix_xarm7", state_dir=state_dir, prep_s=prep_s, graded_s=graded_s,
               idle_timeout_s=30.0, send_timeout_s=30.0, freeze_timeout_s=30.0, trace=False)
    state = {"service_start": time.time(), "started": False}
    state_path = os.path.join(state_dir, "state.json")
    S.atomic_write_json(state_path, state)
    meta = {"episode": "graded-01", "seed_sha256": "0" * 64,
            "oracle_token_sha256": hashlib.sha256(TOKEN.encode()).hexdigest() if oracle else None}
    box = {"calls": [], "faults": [], "servers": []}
    ready = threading.Event()

    def main_thread():
        def builder(privileged):
            srv = StubServer(box["calls"], box["faults"], privileged)
            box["servers"].append(srv)
            return srv

        server = builder(False)
        log = S.Log(os.path.join(state_dir, "service.log"), 1 << 24)
        reqlog = S.Log(os.path.join(state_dir, "requests.jsonl"), 1 << 24)
        svc = S.Service(cfg, log, reqlog, state, state_path, os.path.join(state_dir, "record.json"), server=server,
                        meta=meta, builder=builder, freeze_chan=worker_end)
        svc.RequestError = RequestError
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

    def call(self, op, **args):
        self.sock.sendall((json.dumps(dict(args, op=op)) + "\n").encode())
        return json.loads(self.f.readline())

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


def _record(tmp, until, timeout=15.0):
    deadline = time.time() + timeout
    rec = {}
    while time.time() < deadline:
        p = Path(tmp, "state", "record.json")
        rec = json.loads(p.read_text()) if p.exists() else {}
        if until(rec):
            break
        time.sleep(0.1)
    return rec


def test_every_workcell_call_runs_on_the_thread_that_built_it_across_ten_connections():
    tmp = tempfile.mkdtemp(prefix="uav1t-")
    path, box = _service(tmp)
    c = _connect(path)
    assert c.call("camera", name="top")["error"].startswith("not_started")    # nothing of the episode before the start
    assert [w for _, w in box["calls"] if w.startswith("handle:")] == []
    started = c.call("start")
    assert started["ok"] is True and started["result"]["program_frozen"]["status"] == "ok"
    c.close()
    for k in range(10):                        # ten connections in a row, each asking both cameras
        c = _connect(path)
        for cam in ("top", "wrist"):
            assert c.call("camera", name=cam)["ok"] is True
            assert c.call("step", ticks=5)["ok"] is True
        assert c.call("status")["result"]["camera_frames"] == 2 * (k + 1)
        c.close()
    c = _connect(path)
    assert c.call("finish")["ok"] is True
    assert c.call("status")["result"]["end_reason"] == "finish"
    c.close()
    assert box["faults"] == [], "a colour or depth render or a close ran on another thread than its context's"
    assert _cell_threads(box) == {box["ident"]}, "a workcell call ran on another thread than the workcell's"
    whats = [w for _, w in box["calls"]]
    assert whats.count("handle:camera") == 20 and "close" in whats and "cell.result" in whats
    rec = json.loads(Path(tmp, "state", "record.json").read_text())
    assert rec["started"] is True and rec["ended"] is True and rec["end_reason"] == "finish"
    assert rec["snapshot_status"] == "ok" and rec["snapshot_at"] == "graded_start"
    log = [json.loads(line) for line in Path(tmp, "state", "service.log").read_text().splitlines()]
    assert {r["conn"] for r in log if r["kind"] == "connect"} == set(range(1, 13))
    assert not [r for r in log if r["kind"] in ("internal_error", "ticker_error", "cell_error", "score_failed")]


def test_the_one_client_rule_holds():
    tmp = tempfile.mkdtemp(prefix="uav1t-")
    path, box = _service(tmp)
    first = _connect(path)
    second = _Client(path)
    assert second.greeting.get("error") == "busy"
    second.close()
    assert first.call("status")["result"]["started"] is False
    first.close()


def test_the_oracle_start_builds_its_workcell_and_closes_the_replaced_one_on_the_cell_thread():
    tmp = tempfile.mkdtemp(prefix="uav1t-")
    path, box = _service(tmp, oracle=True)
    c = _connect(path)
    assert c.call("start", oracle_token=TOKEN)["result"]["started"] is True
    c.close()
    c = _connect(path)
    assert c.call("reference_assemble")["ok"] is True
    assert c.call("camera", name="top")["ok"] is True
    c.close()
    assert len(box["servers"]) == 2 and box["servers"][1].privileged is True
    assert "close" in [w for _, w in box["calls"]]                  # the replaced workcell's camera session
    assert _cell_threads(box) == {box["ident"]}
    assert box["faults"] == []


def test_the_graded_window_ends_the_episode_and_closes_the_cameras_on_the_cell_thread():
    tmp = tempfile.mkdtemp(prefix="uav1t-")
    path, box = _service(tmp, graded_s=1.0)
    c = _connect(path)
    c.call("start")
    assert c.call("camera", name="wrist")["ok"] is True
    c.close()
    rec = _record(tmp, lambda r: r.get("ended"))      # no request: the cell thread's own loop ends the episode
    assert rec.get("end_reason") == "graded_window"
    assert "close" in [w for _, w in box["calls"]]
    assert _cell_threads(box) == {box["ident"]}
    assert box["faults"] == []


def test_the_start_windows_close_closes_the_cameras_on_the_cell_thread():
    tmp = tempfile.mkdtemp(prefix="uav1t-")
    path, box = _service(tmp, prep_s=1.0)
    rec = _record(tmp, lambda r: r.get("prep_window_closed"))
    assert rec.get("prep_window_closed") is True and rec.get("snapshot_status") == "ok"
    assert "close" in [w for _, w in box["calls"]]
    assert _cell_threads(box) == {box["ident"]}


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
