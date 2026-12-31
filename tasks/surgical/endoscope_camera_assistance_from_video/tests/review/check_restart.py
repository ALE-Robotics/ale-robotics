"""Regression for the camera retry path, using the real pipe and a deterministic RGB source."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from endosim.render_client import Renderer, RendererError

# Only rasterization and the USD stage are replaced. Keep the dispatch, loading,
# encoding, client lifecycle, and the two processes' length-prefixed messages.
STAGE = """
CLOCK_SLOTS = 8
CLOCK_U0, CLOCK_PITCH, CLOCK_V, CLOCK_PX = 10.0, 10.0, 12.0, 8.0

class Scene:
    def __init__(self, stage, spec, tmp):
        pass

    def apply(self, state):
        self.state = state
"""
CAMERA = """
import tempfile
import numpy as np
import cv2
cv2.setNumThreads(1)
from . import model

def setup(self):
    self.tmp = tempfile.mkdtemp()
    self.start_s = 0.0
    self.pinned = {}
    self.absent = []
    self.stats = {"frames": 0}
    self.app = type("App", (), {"close": lambda self: None})()

def capture(self, serial):
    state = self.scene.state
    assert state["serial"] == serial
    j, i = np.ogrid[:model.IMAGE_H, :model.IMAGE_W]
    base = (i + 2 * j + 13 * state["step"] + (80 if "post_source_serial" in state else 0)) % 255
    return np.stack([base, base // 2, (base + 47) % 255], -1).astype(np.uint8), 1

Server.__init__ = setup
Server._new_stage = lambda self: None
Server._product = lambda self, stage: None
Server._fresh = capture
"""
LOOK = {"texture_seed": 231, "white_balance": [1.0, 1.1, 0.9], "smoke_tint": [0.6, 0.4, 0.2],
        "noise_sigma": 3.0}
SPEC = {"look": LOOK}


class Loss(Renderer):
    fail = None
    fired = 0

    def _call(self, message, timeout):
        drop = self.fail and message['cmd'] == "render" and message["state"]["serial"] == self.fail[0]
        if drop:
            _, timing = self.fail
            self.fail = None
            self.fired += 1
            if timing == "before":
                raise RendererError("test interruption before the request")
            super()._call(message, timeout)
            raise RendererError("test interruption before acceptance")
        return super()._call(message, timeout)


def series(delay):
    recent = []
    rows = []
    for t in range(9):
        s = dict(step=t, serial=len(rows)+1, smoke=0.2, flow_px=[5., -3.],
                 smear=t//3, post_history_length=delay+1)
        recent.append(s)
        rows.append(s)
        if t in (4, 6, 8):
            origin = recent[-delay-1]
            rows.append(dict(origin, serial=len(rows)+1, post_source_serial=origin['serial']))
    return rows


def run(path, lag, fail):
    events = []
    r = Loss(str(path), start_timeout=30., render_timeout=15.,
             around_restart=(lambda: events.append("pause"), lambda: events.append("ready")))
    frames = []
    try:
        r.load(SPEC)
        r.fail = fail
        for state in series(lag):
            raw = state["serial"] % 2 == 0
            value = r.render(state, raw=raw)
            pair = value if raw else (value,)
            assert pair[0].startswith(b"\xff\xd8") and (not raw or pair[1].startswith(b"\x89PNG"))
            frames.append([hashlib.sha256(x).hexdigest() for x in pair])
        assert r.frames == 12 and r.extra_renders == 0
        assert r.restarts == int(fail is not None) == r.fired
        assert events == ["ready"] + (["pause", "ready"] if fail else [])
        r.load(SPEC)
        assert hashlib.sha256(r.render(series(lag)[0])).hexdigest() == frames[0][0]
        return frames, None
    except RendererError as exc:
        assert r.fired == 1
        return frames, type(exc).__name__ + "-" + ("missing-history" if "KeyError" in str(exc) else "other")
    finally:
        r.close()


def main():
    results = []
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        src = BASE / "endosim"
        dst = path / "endosim"
        dst.mkdir()
        for k in ("__init__", "model", "post", "render_server"):
            shutil.copyfile(src / (k+".py"), dst / (k+".py"))
        (dst / "scene.py").write_text(STAGE)
        with (dst / "render_server.py").open("a") as f:
            f.write("\n" + CAMERA)
        for lag in (1, 2, 3):
            base, issue = run(path, lag, None)
            assert not issue
            print("base", lag, hashlib.sha256(json.dumps(base).encode()).hexdigest(), flush=True)
            for serial in (5, 6):
                for timing in ("before", "after"):
                    check, issue = run(path, lag, (serial, timing))
                    assert check[:serial-1] == base[:serial-1]
                    different = sum(a != b for a, b in zip(check, base))
                    row = [lag, serial, timing, len(check), issue, different]
                    print("test", *row, flush=True)
                    results.append(row)
    assert len(results) == 12 and all(n == 12 and issue is None and diff == 0
                                      for _, _, _, n, issue, diff in results)


if __name__ == "__main__":
    main()
