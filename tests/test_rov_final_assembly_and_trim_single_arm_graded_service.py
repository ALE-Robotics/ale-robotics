"""rov_final_assembly_and_trim_single_arm: the graded episode's cell service runs every cell call on ONE thread.

The cell's cameras render through MuJoCo's Filament, which is bound to the thread that made it: a frame asked on
another thread aborts the worker, and the episode then ends with its last record (worker_restart). So the service
(environment/setup/online/service.py) builds the cell on the worker's main thread and answers every request there;
connection threads only read requests, hand them over and write the replies. The record's running summary
(summary_now: the cell's own finalize with its session close shadowed), the start window's close (which closes the
camera session) and the episode's end run on that thread too.

Runs the service's own Service class (the module is imported from its path; it imports only the standard library at
module level) behind a real unix socket, with a stand-in for the cell that records the thread of every call made into
it and fails a frame asked, or a session closed, on another thread than its first frame's, and a stand-in for the root
supervisor's freeze. The service's serve() runs on a thread of the test that also builds the cell, as the worker's main
thread does. No Docker, no MuJoCo.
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
           / "tasks/underwater/rov_final_assembly_and_trim_single_arm/environment/setup/online/service.py")
TOKEN = "test-oracle-token"
_KEEP = []                                     # listeners and services stay open: their daemon threads stay idle


def _module():
    spec = importlib.util.spec_from_file_location("rov_graded_service_under_test", SERVICE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


S = _module()


class StubCell:
    """The cell's surface the service uses (RovInfoServer's), each call recorded with its thread; a camera frame asked,
    or the camera session closed, on another thread than the first frame's is a failure, as the cell's Filament
    renderer would abort there."""

    def __init__(self, calls):
        self.calls_log = calls
        self.privileged = False
        self.done, self.done_reason = False, None
        self.data = types.SimpleNamespace(time=0.0)
        self.step_calls = self.tick_count = self.frames_used = self.render_failures = 0
        self.wall_start, self.wall_used = None, 0.0
        self.frames_by_camera, self.calls = {}, {}
        self.fastened = False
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
            n = int(params.get("n_ticks", 1))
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

    def _end(self, reason):
        self._note("_end")
        if not self.done:
            self.done, self.done_reason = True, reason

    def _close_session(self):
        self._note("_close_session")
        if self.render_thread is not None and self.render_thread != threading.get_ident():
            self.render_faults.append("_close_session")

    def finalize(self, functional_rng=None, run_functional_check=False):
        """The cell's summary (summary_now calls it with _close_session shadowed and done restored afterwards)."""
        self._note("finalize")
        self._close_session()
        if not self.done:
            self._end("solve_returned")
        w = {"m1": 3.0, "m2": 1.5}
        stage = (3.0 if self.fastened else 0.0) / 15.5
        return {
            "done_reason": self.done_reason, "sim_time_s": float(self.data.time), "ticks": int(self.tick_count),
            "mates": [{"id": "m1", "achieved": self.fastened, "fastened": self.fastened}],
            "weights": w, "stage_score": stage, "trim": 0.0, "trim_eval": {"n_ballast": 0},
            "n_achieved": int(self.fastened), "n_fastened": int(self.fastened), "all_mates": False,
            "locked_off": [], "scrapped": [], "violations": [], "hard_ok": True,
            "robot_contact_violations": 0, "part_force_violations": 0, "watch": {}, "cell_metrics": {},
            "illegal_call_count": 0, "calls": dict(self.calls), "step_calls": int(self.step_calls),
            "camera_frames": dict(self.frames_by_camera), "camera_frames_total": int(self.frames_used),
            "render_wall_s": 0.0, "render_failures": 0, "privileged_mode": bool(self.privileged), "seed": 0,
        }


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


def _service(tmp, graded_s=10800.0, prep_s=3600.0, oracle=False):
    """A service behind a unix socket in `tmp`; returns (socket path, box) once its cell thread serves. box: the cell
    thread's ident, the recorded calls, the cell, the service."""
    state_dir = os.path.join(tmp, "state")
    os.makedirs(state_dir)
    sock_path = os.path.join(tmp, "cell.sock")
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(sock_path)
    listener.listen(8)
    sup, worker_end = socket.socketpair()
    threading.Thread(target=_supervisor, args=(sup,), daemon=True).start()
    cfg = dict(S.DEFAULTS, task="rov_final_assembly_and_trim_single_arm", state_dir=state_dir, prep_s=prep_s,
               graded_s=graded_s, idle_timeout_s=30.0, send_timeout_s=30.0, freeze_timeout_s=30.0)
    state = {"service_start": time.time(), "started": False}
    state_path = os.path.join(state_dir, "state.json")
    S.atomic_write_json(state_path, state)
    meta = {"episode": "E3", "seed_sha256": "0" * 64,
            "oracle_token_sha256": hashlib.sha256(TOKEN.encode()).hexdigest() if oracle else None}
    box = {"calls": []}
    ready = threading.Event()

    def main_thread():
        cell = StubCell(box["calls"])
        log = S.Log(os.path.join(state_dir, "service.log"), 1 << 24)
        reqlog = S.Log(os.path.join(state_dir, "requests.jsonl"), 1 << 24)
        svc = S.Service(cfg, log, reqlog, state, state_path, os.path.join(state_dir, "record.json"), server=cell,
                        meta=meta, trace=None, freeze_chan=worker_end)
        box.update(ident=threading.get_ident(), svc=svc, cell=cell)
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


def test_every_cell_call_runs_on_the_thread_that_built_the_cell_across_ten_connections():
    tmp = tempfile.mkdtemp(prefix="rov1t-")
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
            assert "result" in c.call("step", n_ticks=5)
        assert c.call("status")["result"]["camera_frames"] == 2 * (k + 1)
        c.close()
        time.sleep(0.3)                        # a pending record write (summary_now) between connections
    c = _connect(path)
    assert c.call("finish")["result"]["ok"] is True
    assert c.call("status")["result"]["end_reason"] == "finish"
    c.close()
    cell = box["cell"]
    assert cell.render_faults == []
    assert _cell_threads(box) == {box["ident"]}, "a cell call ran on another thread than the cell's"
    whats = [w for _, w in box["calls"]]
    assert whats.count("handle:get_camera") == 20
    assert whats.count("finalize") >= 3, "summary_now (the running record) and the end both call finalize"
    rec = json.loads(Path(tmp, "state", "record.json").read_text())
    assert rec["started"] is True and rec["ended"] is True and rec["end_reason"] == "finish"
    assert rec["snapshot_status"] == "ok" and rec["snapshot_at"] == "graded_start"
    log = [json.loads(line) for line in Path(tmp, "state", "service.log").read_text().splitlines()]
    assert {r["conn"] for r in log if r["kind"] == "connect"} == set(range(1, 13))
    assert not [r for r in log if r["kind"] in ("internal_error", "ticker_error", "cell_error", "score_failed")]


def test_the_one_client_rule_holds():
    tmp = tempfile.mkdtemp(prefix="rov1t-")
    path, box = _service(tmp)
    first = _connect(path)
    second = _Client(path)
    assert second.greeting.get("error") == "busy"
    second.close()
    assert first.call("status")["result"]["started"] is False
    first.close()


def test_the_oracle_start_and_the_privileged_calls_run_on_the_cell_thread():
    tmp = tempfile.mkdtemp(prefix="rov1t-")
    path, box = _service(tmp, oracle=True)
    c = _connect(path)
    assert c.call("start", oracle_token=TOKEN)["result"]["started"] is True
    c.close()
    c = _connect(path)
    assert c.call("reference_assemble")["result"]["ok"] is True
    assert c.call("get_camera", name="top")["result"]["ok"] is True
    c.close()
    assert box["cell"].privileged is True
    assert _cell_threads(box) == {box["ident"]}


def test_the_graded_window_ends_the_episode_on_the_cell_thread():
    tmp = tempfile.mkdtemp(prefix="rov1t-")
    path, box = _service(tmp, graded_s=1.0)
    c = _connect(path)
    c.call("start")
    assert c.call("get_camera", name="top")["result"]["ok"] is True
    c.close()
    rec = _record(tmp, lambda r: r.get("ended"))      # no request: the cell thread's own loop ends the episode
    assert rec.get("end_reason") == "graded_window"
    assert "_end" in [w for _, w in box["calls"]]
    assert _cell_threads(box) == {box["ident"]}
    assert box["cell"].render_faults == []


def test_the_start_windows_close_closes_the_camera_session_on_the_cell_thread():
    tmp = tempfile.mkdtemp(prefix="rov1t-")
    path, box = _service(tmp, prep_s=1.0)
    rec = _record(tmp, lambda r: r.get("prep_window_closed"))
    assert rec.get("prep_window_closed") is True and rec.get("snapshot_status") == "ok"
    assert "_close_session" in [w for _, w in box["calls"]]
    assert _cell_threads(box) == {box["ident"]}


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
