"""Exercise the grader in the task image with a terminal cell and a synthetic controller.

Each scenario runs in a separate process because the watchdog terminates its process.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def fixture(mode):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import verify as v

    class Cell:
        def __init__(self, catalog):
            self.done = mode in ("normal", "budget", "finish")
            self.t = 0

        def reset(self, *args):
            if mode in ("wall", "hard"):
                time.sleep(0.5)
            return {"t": 0}

        def finish(self):
            if mode == "finish":
                time.sleep(0.5)
            return dict(cartons=[{"shipped": True}], steps=1, shipped_volume_fraction=1.0)

        def close(self):
            pass

    class Solver:
        def __init__(self, **kwargs):
            self.waited = 0

        def reset(self):
            if mode == "budget":
                self.waited += 700.0

        def act(self, *args):
            print("ACTION REQUEST", flush=True)
            raise v.SolverAborted("late fixture reply")

        def close(self):
            pass

    def collect(verdict, **kwargs):
        scores = verdict["rewards"]
        print("VERDICT", scores["reward"], flush=True)
        if mode == "budget":
            assert verdict["metrics"]["controller_budget_cuts"] == verdict["metrics"]["episodes"]

    v.check_arithmetic = lambda *_: None
    v.secure_exec_path = lambda: []
    v.stage_config = lambda: dict(wall_cap_s=0.15 if mode in ("wall", "finish") else 10,
                                  hard_deadline_s=0.15 if mode == "hard" else 15, probe_rate=0.0)
    v.read_anchor = lambda: (1.0, {})
    v._agent_ids = lambda: (os.getuid(), os.getgid())
    v.agent_user = lambda: "fixture"
    v.os.path.expanduser = lambda _: os.getcwd()
    v.stage_submission = lambda *_: "submission"
    v.clear_agent_account = lambda: None
    v.kill_agent_processes = lambda *a, **kw: True
    v.egress_self_test = lambda *_: True
    v.pc.PalletCell = Cell
    v.GuardedSolver = Solver
    v.write_verdict = collect
    v.main()


def check():
    for mode in ("normal", "budget", "abort", "wall", "finish", "hard"):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "submission"
            path.mkdir()
            (path / "run.sh").touch()
            out = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), mode],
                                 capture_output=True, text=True, cwd=tmp, timeout=30)
        if mode in ("normal", "budget", "abort"):
            assert out.returncode == 0, out.stderr
            expected = "0.0" if mode == "abort" else "1.0"
            assert "VERDICT " + expected in out.stdout, out.stdout
        else:
            assert out.returncode == 1 and "TASK ERROR" in out.stderr, (out.stdout, out.stderr)
            assert "ACTION REQUEST" not in out.stdout and "VERDICT" not in out.stdout, out.stdout
        print(mode, "passed")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        check()
    else:
        fixture(sys.argv[1])
