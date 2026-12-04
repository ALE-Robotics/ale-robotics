"""Run your controller on a commissioning bench the way the grader runs it.

    /opt/venv/bin/python3 /home/user/commission/run_bench.py --unit d0 --episode 0
        [--submission /home/user/submission] [--max-steps N] [--images DIR [--every N]]

It copies the submission folder to an empty temporary home, starts `bash run.sh` there with only PATH, HOME, LANG
and the numerics variables set, only AF_UNIX sockets (the grader's filter) and at the lowest scheduling priority
(`nice` 19), and speaks the grading wire: READY within 120 s, `reset`, then `act` requests with the bench's
observations, each reply within 30 s (the time to read the request counts) and at most 4 MiB; about 1 % of steps
are asked twice with a perturbed copy, and only the reply to the real observation is applied. The bench is one of
the commissioning service's development bays; every step uses bench time of your window.

It prints what the grader would know about your controller, and nothing about the restocking: how the episode
ended (your controller sent [0], the step count reached 9000, an unstable simulation, a controller fault), the
steps, the controller's time (its replies plus 0.1 s per image asked for, against 750 s an episode on average: the
grading budget is 9000 s over the 12 graded episodes), the repeated-step check. How the restocking went you judge
from what the cameras show: `--images DIR` saves the four cameras' images at the start, every `--every` steps
(default: never) and at the end (PNG).

Two differences to grading remain. (1) Here one controller process runs one episode. The grader runs all 12 episodes
through one process, with a `reset` between them, so a controller that keeps state from one episode into the next
is not tested here (`helpers/wire_skeleton.py` builds a new controller at every `reset`). (2) At grading the
controller's home holds the submission folder and nothing else; here your real home still exists under its own path,
so this cannot show a controller that reads a file outside its folder by its full path.

The controller is started first and the bench is staged only once it has printed READY: a controller that fails to
start costs no bench time, and its process is stopped.
"""

import argparse
import fcntl
import json
import math
import os
import queue
import random
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from commission.client import Bench, BenchError, decode_image  # noqa: E402

READY_TIMEOUT, STEP_TIMEOUT, MAX_LINE = 120.0, 30.0, 1 << 22
PROBE_RATE, IMAGE_COST, BUDGET_PER_EPISODE = 0.01, 0.1, 9000.0 / 12
CAMS = (("left", 1), ("right", 2), ("wrist", 4), ("overview", 8))

_FILTER_SRC = r'''
import ctypes, os, platform, struct, sys
ARCH = {"x86_64": (0xC000003E, 41, 53, 425, 0x40000000), "aarch64": (0xC00000B7, 198, 199, 425, 0)}
def ins(c, jt, jf, k): return struct.pack("HBBI", c, jt, jf, k)
audit, ns, nsp, nu, x32 = ARCH[platform.machine()]
deny = 0x00050000 | 1; allow = 0x7FFF0000
p = [ins(0x20,0,0,4), ins(0x15,1,0,audit), ins(0x06,0,0,deny), ins(0x20,0,0,0)]
if x32: p += [ins(0x35,0,1,x32), ins(0x06,0,0,deny)]
p += [ins(0x15,0,1,nu), ins(0x06,0,0,deny), ins(0x15,2,0,ns), ins(0x15,1,0,nsp), ins(0x06,0,0,allow),
      ins(0x20,0,0,16), ins(0x15,0,1,1), ins(0x06,0,0,allow), ins(0x06,0,0,deny)]
prog = b"".join(p); buf = ctypes.create_string_buffer(prog, len(prog))
class F(ctypes.Structure): _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]
f = F(len(prog) // 8, ctypes.cast(buf, ctypes.c_void_p)); libc = ctypes.CDLL(None, use_errno=True)
if libc.prctl(38, 1, 0, 0, 0) != 0 or libc.prctl(22, 2, ctypes.byref(f), 0, 0) != 0:
    sys.stderr.write("[bench] could not install the network filter\n")
env = {"PATH": "/opt/venv/bin:/usr/local/bin:/usr/bin:/bin", "HOME": "/home/user", "LANG": "C.UTF-8",
       "OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256",
       "NPY_DISABLE_CPU_FEATURES": "X86_V4 AVX512_ICL AVX512_SPR",
       "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "OPENCV_IPP": "avx2"}
try:
    flags = set(open("/proc/cpuinfo").read().split())
except OSError:
    flags = set()
if "avx512f" in flags:
    env["OPENCV_CPU_DISABLE"] = "AVX512-SKX"
try:
    os.nice(19)        # as at grading: the controller yields to the simulation and the drawing
except OSError:
    pass
os.execvpe("bash", ["bash", "run.sh"], env)
'''


class WireError(Exception):
    pass


class Controller(object):
    """Your controller over the grading wire, started from a fresh copy of the submission folder."""

    def __init__(self, submission):
        self.home = tempfile.mkdtemp(prefix="bench-home-")
        self.dir = os.path.join(self.home, "submission")
        self.proc = None
        self.seconds = 0.0
        t0 = None
        try:
            shutil.copytree(submission, self.dir, symlinks=True)
            t0 = time.monotonic()
            self.proc = subprocess.Popen([sys.executable, "-I", "-c", _FILTER_SRC.replace("/home/user", self.home)],
                                         cwd=self.dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         universal_newlines=True, bufsize=1, start_new_session=True)
            self.lines = queue.Queue()
            threading.Thread(target=self._pump, daemon=True).start()
            deadline = t0 + READY_TIMEOUT
            for _ in range(200):
                if self._read(deadline - time.monotonic(), "READY").strip() == "READY":
                    return
            raise WireError("the controller never printed READY")
        except BaseException:
            self.kill()                  # a controller that did not start is not left running, nor its folder
            raise
        finally:
            if t0 is not None:
                self.seconds += time.monotonic() - t0

    def _pump(self):
        while True:
            try:
                line = self.proc.stdout.readline(MAX_LINE + 1)
            except (ValueError, OSError):
                break
            if not line or (len(line) > MAX_LINE and not line.endswith("\n")):
                break
            self.lines.put(line)
        self.lines.put(None)

    def _read(self, timeout, what):
        try:
            line = self.lines.get(timeout=max(0.0, timeout))
        except queue.Empty:
            raise WireError("the controller exceeded its {} deadline".format(what))
        if line is None:
            raise WireError("the controller closed its stdout (or wrote a line over the length cap)")
        return line

    def _write(self, text, deadline):
        """As the grader writes a request: a chunk at a time as the pipe drains, against the reply's deadline."""
        data = memoryview(text.encode("utf-8"))
        fd = self.proc.stdin.fileno()
        flags = fcntl.fcntl(fd, fcntl.F_GETFL)
        fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        try:
            while data:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([], [fd], [], left)[1]:
                    raise WireError("the controller exceeded its 30 s reply deadline (it did not read the request)")
                try:
                    data = data[os.write(fd, data[:65536]):]
                except BlockingIOError:
                    continue
        finally:
            fcntl.fcntl(fd, fcntl.F_SETFL, flags)

    def request(self, msg):
        t0 = time.monotonic()
        try:
            deadline = t0 + STEP_TIMEOUT
            self._write(json.dumps(msg) + "\n", deadline)
            while True:
                line = self._read(deadline - time.monotonic(), "30 s reply").strip()
                if line:
                    break
            try:
                reply = json.loads(line)
            except ValueError:
                raise WireError("non-JSON output on the protocol stdout: {!r}".format(line[:80]))
            if not isinstance(reply, dict):
                raise WireError("the reply is not a JSON object")
            return reply
        except OSError as exc:
            raise WireError(str(exc)[:200])
        finally:
            self.seconds += time.monotonic() - t0

    def act(self, t, obs):
        reply = self.request({"type": "act", "t": t, "obs": obs})
        if "action" not in reply:
            raise WireError("the reply has no action: {}".format(str(reply.get("error", ""))[:120]))
        return reply["action"]

    def stop(self):
        try:
            self.request({"type": "close"})
        except WireError:
            pass
        self.kill()

    def kill(self):
        if self.proc is not None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                self.proc.wait(timeout=10)
            except (subprocess.TimeoutExpired, OSError):
                pass
        shutil.rmtree(self.home, ignore_errors=True)


def valid_action(action):
    """The grader's check: 9, 16 or 10 finite numbers (the camera bits an integer 0-15), or [0]."""
    if not isinstance(action, list) or len(action) not in (1, 9, 10, 16):
        return False
    for x in action:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
            return False
    if len(action) == 1:
        return action[0] == 0
    cams = action[9] if len(action) == 10 else action[8]
    return 0 <= cams <= 15 and float(cams).is_integer()


def images_asked(action):
    if len(action) == 1:
        return 0
    return bin(int(action[9] if len(action) == 10 else action[8]) & 15).count("1")


def still(action):
    """[0], or a 9-number reply whose six motion numbers and lift number are all within 1e-9 of zero: no motion."""
    if isinstance(action, list) and len(action) == 1 and action[0] == 0 and not isinstance(action[0], bool):
        return True
    if not isinstance(action, list) or len(action) != 9:
        return False
    for x in action[:6] + action[7:8]:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or abs(x) > 1e-9:
            return False
    return True


def differ(a, b):
    try:
        aa, bb = [float(v) for v in a], [float(v) for v in b]
    except (TypeError, ValueError):
        return False
    # the grader's rule: two replies of different lengths do NOT count as differing
    return len(aa) == len(bb) and max([abs(x - y) for x, y in zip(aa, bb)] or [0.0]) > 1e-4


def save_images(obs, folder, tag):
    os.makedirs(folder, exist_ok=True)
    for cam, _bit in CAMS:
        raw, shape = decode_image(obs[cam])
        if not shape[0]:
            continue
        try:
            from PIL import Image
            Image.frombytes("RGB", (shape[1], shape[0]), raw).save(os.path.join(folder, "{}_{}.png".format(tag, cam)))
        except ImportError:
            with open(os.path.join(folder, "{}_{}_{}x{}.rgb".format(tag, cam, shape[1], shape[0])), "wb") as f:
                f.write(raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unit", required=True)
    ap.add_argument("--episode", type=int, default=0)
    ap.add_argument("--submission", default="/home/user/submission")
    ap.add_argument("--max-steps", type=int, default=0, help="stop after this many steps (0: run to the episode's end)")
    ap.add_argument("--images", default=None)
    ap.add_argument("--every", type=int, default=0)
    a = ap.parse_args()
    if not os.path.isfile(os.path.join(a.submission, "run.sh")):
        print(json.dumps({"error": "no run.sh in {}".format(a.submission)}))
        return 2
    out = {"unit": a.unit, "episode": a.episode}
    rng = random.Random()
    pairs = differed = idle = images = steps = 0
    ended = None
    # the controller first, the bench once it has printed READY: a controller that does not start costs no bench time
    t_start = time.monotonic()
    try:
        ctl = Controller(a.submission)
    except WireError as exc:
        out.update({"ended": "the controller did not start (at grading every episode would score 0): {}".format(exc),
                    "steps": 0, "controller_seconds": round(time.monotonic() - t_start, 1),
                    "note": "no bench was staged and no bench time was used"})
        print(json.dumps(out, indent=1))
        return 0
    try:
        bench = Bench()
    except OSError as exc:
        ctl.stop()
        print(json.dumps({"error": "the commissioning service is not reachable: {}".format(exc)}))
        return 1
    try:
        r = bench.reset(a.unit, a.episode)
        obs = r["obs"]
        steps = obs.get("t", 0)
        if a.images:
            save_images(obs, a.images, "start")      # the first observation carries all four images
        ctl.request({"type": "reset"})
        done, t = False, 0
        while not done:
            if rng.random() < PROBE_RATE:
                other = bench.probe()["obs"]
                if rng.random() < 0.5:
                    b = ctl.act(t, other)
                    act = ctl.act(t, obs)
                else:
                    act = ctl.act(t, obs)
                    b = ctl.act(t, other)
                if still(act) and still(b):
                    idle += 1
                else:
                    pairs += 1
                    differed += int(differ(act, b))
            else:
                act = ctl.act(t, obs)
            if not valid_action(act):
                raise WireError("malformed action: 9, 16 or 10 finite numbers (the camera bits an integer 0-15), "
                                "or [0]")
            images += images_asked(act)
            r = bench.step(act)
            obs, done, ended = r["obs"], r["done"], r["ended"]
            t += 1
            steps = obs.get("t", steps)
            if a.images and a.every and t % a.every == 0 and not done:
                save_images(bench.look(15)["obs"], a.images, "step{:05d}".format(t))
            if a.max_steps and t >= a.max_steps and not done:
                ended, done = "stopped by --max-steps", True
        if a.images:
            save_images(bench.look(15)["obs"], a.images, "end")
    except WireError as exc:
        ended = "controller fault (it would score the episode 0): {}".format(exc)
    except BenchError as exc:
        ended = "bench: {}".format(exc)
    finally:
        ctl.stop()
        try:
            out["steps_left"] = bench.status()["steps_left"]
        except (BenchError, OSError, ValueError):
            pass
        bench.close()
    seconds = ctl.seconds + IMAGE_COST * images
    out.update({"ended": ended, "steps": steps, "controller_seconds": round(seconds, 1), "images_asked": images,
                "within_controller_time_budget": seconds <= BUDGET_PER_EPISODE,
                "repeated_t_pairs": pairs, "repeated_t_pairs_that_differed": differed,
                "repeated_t_pairs_not_counted_no_motion": idle,
                "note": "a development bench; nothing here says how the restocking went"})
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
