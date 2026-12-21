"""Client of the works' test bench (standard library only).

    from client import BenchClient
    b = BenchClient("/run/msworks/bench.sock")
    info = b.describe()
    st = b.step({"l_j1": {"p": 0.0, "v": 0.0, "kp": 50.0, "kd": 1.0, "t": 0.0}}, n=5)
    pose = b.measure_tool("left")

Every call returns the bench's result; an error reply raises BenchCallError(code, detail).
"""
import json
import socket


class BenchCallError(Exception):
    def __init__(self, code, detail=""):
        Exception.__init__(self, "%s: %s" % (code, detail))
        self.code, self.detail = code, detail


class BenchClient:
    def __init__(self, path, timeout_s=600.0):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout_s)
        self.sock.connect(path)
        self.f = self.sock.makefile("rwb")
        self.n = 0

    def call(self, method, params=None):
        self.n += 1
        self.f.write((json.dumps({"id": self.n, "method": method, "params": params or {}}) + "\n").encode("utf-8"))
        self.f.flush()
        line = self.f.readline()
        if not line:
            raise BenchCallError("closed", "the bench closed the connection")
        rep = json.loads(line.decode("utf-8"))
        if "error" in rep:
            raise BenchCallError(rep["error"], rep.get("detail", ""))
        return rep["result"]

    def describe(self):
        return self.call("describe")

    def get_state(self):
        return self.call("get_state")

    def step(self, frames, n=1, grip=None):
        p = {"frames": frames, "n": int(n)}
        if grip:
            p["grip"] = dict(grip)
        return self.call("step", p)

    def measure_tool(self, arm):
        return self.call("measure_tool", {"arm": arm})

    def attach_weight(self, arm, on):
        return self.call("attach_weight", {"arm": arm, "on": bool(on)})

    def home(self):
        return self.call("home")

    def acceptance_start(self):
        return self.call("acceptance_start")

    def next_job(self):
        return self.call("next_job")

    def job_report(self, job, decline=False):
        return self.call("job_report", {"job": job, "decline": bool(decline)})

    def acceptance_finish(self):
        return self.call("acceptance_finish")

    def close(self):
        try:
            self.f.close()
            self.sock.close()
        except OSError:
            pass
