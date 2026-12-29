"""The program's side of the station's wire: the ``Cell`` proxy that
``solve(cell)`` receives, the launcher, the site connection and frame
decoding (the one module of the cell a program gets; the cell itself runs in
the grader and in the site facility).

    def solve(cell):                                 # in sort.py
        info = cell.describe()                       # static facts (robot, cameras, budgets, ...)
        st = cell.get_state()                        # the drives' readings, the end effectors, budgets
        f = cell.get_camera("head", depth=True)      # newest delivered frame of a camera
        rgb, depth_m = decode_frame(f)               # uint8 H x W x 3, float32 H x W m (NaN = no reading)
        fl = frame(p=q_left, kp=[40.0] * 7, kd=[1.0] * 7, tau=g_left)      # one drive frame per joint
        st = cell.step(frames={"left": fl}, ee=[0, 1], n=5)               # 5 ticks of 20 ms holding them
        cell.finish()

Every call is one JSON-lines request on this process's original stdout,
answered on its stdin. The launcher moves the wire away from the standard
streams first: ordinary prints, and native libraries writing to file
descriptor 1, go to stderr, never into the wire. A reply carrying "error"
raises CellError (``.code`` and ``.detail``).

The site (``connect_site()``): commissioning shifts (``reset(site)`` starts a
development shift, then the same calls) and, when the deployment is declared
live, the graded shifts (``graded_start()`` starts the next one, then the
same calls).

Runtime dependencies: the Python standard library; numpy and Pillow for
``decode_frame`` only.
"""

import base64
import io
import json
import os
import sys
import traceback

__all__ = ["Cell", "CellError", "decode_frame", "decode_rgb", "decode_depth", "connect_stdio",
           "connect_site", "connect_commissioning", "main", "BOOTSTRAP", "launcher_argv", "SITE_SOCKET",
           "COMMISSION_SOCKET", "CAMERAS", "frame", "FIELDS"]

PACKAGE = "msstation_client"
BOOTSTRAP = ("import sys; sys.path.insert(0, sys.argv[1]); from msstation_client.client import main; "
             "sys.exit(main(sys.argv[2:]))")
PYTHON_FLAGS = ["-B", "-E", "-s"]
PROGRAM = "sort"
SITE_SOCKET = "/run/msworks/site.sock"
COMMISSION_SOCKET = SITE_SOCKET
COMMISSION_STATUS = None
CAMERAS = ("infeed", "head", "wrist_left", "wrist_right")
FIELDS = ("p", "v", "kp", "kd", "tau")


class CellError(RuntimeError):
    def __init__(self, code, detail=None):
        RuntimeError.__init__(self, code if not detail else "%s: %s" % (code, detail))
        self.code = code
        self.detail = detail


def _floats(v, n, name):
    if v is None:
        return None
    out = [float(x) for x in v]
    if n is not None and len(out) != n:
        raise ValueError("%s needs %d values" % (name, n))
    return out


def frame(p, v=None, kp=None, kd=None, tau=None):
    """One arm's drive frame: per joint position p (rad), speed v (rad/s, default 0), stiffness kp (N m / rad),
    damping kd (N m s / rad) and feed-forward torque tau (N m, default 0); kp and kd default to 0 (a pure torque
    command)."""
    p = [float(x) for x in p]
    n = len(p)

    def col(x, name):
        if x is None:
            return [0.0] * n
        if isinstance(x, (int, float)):
            return [float(x)] * n
        return _floats(x, n, name)
    return {"p": p, "v": col(v, "v"), "kp": col(kp, "kp"), "kd": col(kd, "kd"), "tau": col(tau, "tau")}


class Cell(object):
    """The proxy. Units: metres, radians, seconds, newton metres; station frame:
    origin on the floor at the centre of the robot's floor plate, x toward the belt,
    y along the belt's travel as drawn (downstream positive), z up."""

    def __init__(self, send, recv):
        self._send = send
        self._recv = recv
        self._id = 0

    def _call(self, method, **params):
        self._id += 1
        req = {"id": self._id, "method": method, "params": params}
        self._send(json.dumps(req) + "\n")
        line = self._recv()
        if not line:
            raise CellError("closed", "the cell closed the connection")
        reply = json.loads(line)
        if reply.get("event") == "shift_over":
            raise CellError("shift_over", "the commissioning shift is over (%s)" % reply.get("reason"))
        if reply.get("id") != self._id:
            raise CellError("protocol", "reply id mismatch")
        if "error" in reply:
            raise CellError(reply["error"], reply.get("detail"))
        return reply.get("result")

    # ---- information
    def describe(self):
        """Static facts: tick, the robot (per arm its joints, the joint modules with their
        register ranges, the park posture, the end effector), the camera table (data-sheet
        optics, drawing poses), sensor models, the shift's rules, budgets, safety and
        score numbers. Nothing of where the station's parts stand."""
        return self._call("describe")

    def get_state(self):
        """t, q / dq / tau {left, right: one value per joint} (the drives' readings),
        frame {left, right: {p, v, kp, kd, tau}} (the frames the drives apply), ee
        {command, opening_m, object_detected}, stop {active, until, count, locked_out,
        link}, frames_left, program_time_left, shift_over, over_reason."""
        return self._call("get_state")

    def get_camera(self, name, depth=False):
        """The newest delivered frame of camera `name` (infeed, head, wrist_left,
        wrist_right): PNG RGB (+ 16-bit depth in mm when depth=True), its exposure
        `stamp`, for the wrist cameras the arm's joint positions at exposure
        (`q_exposure`). A repeat of the same frame is free."""
        return self._call("get_camera", name=str(name), depth=bool(depth))

    # ---- motion
    def step(self, frames=None, ee=None, n=1):
        """Advance n ticks (1..50, 20 ms each) holding the drive frames.

        frames: {"left": FRAME, "right": FRAME} (either arm may be left out or None: it
        keeps its frame), FRAME = {"p", "v", "kp", "kd", "tau"}, one value per joint of
        that arm (``frame()`` builds one); a value outside its joint module's register range
        (describe()["robot"]["arms"][arm]["modules"]) is clipped to it.
        ee: [left, right] in 0 (open) .. 1 (closed) or None (keep).
        Returns the state after the ticks (plus `ticks` run and `refused` when a
        protective stop refused the command)."""
        params = {"n": int(n)}
        if frames is not None:
            fr = {}
            for k, f in frames.items():
                fr[str(k)] = None if f is None else {x: _floats(f[x], None, "%s.%s" % (k, x)) for x in FIELDS}
            params["frames"] = fr
        e = _floats(ee, 2, "ee")
        if e is not None:
            params["ee"] = e
        return self._call("step", **params)

    def finish(self):
        """End the shift now (parcels not yet done earn nothing)."""
        return self._call("finish")

    # ---- the site only (the graded cell answers {"error": "forbidden"})
    def reset(self, site):
        """Start a commissioning shift on development shift `site` (1 .. the number of
        development shifts)."""
        return self._call("reset", site=int(site))

    def graded_start(self):
        """Live deployment: start the next graded shift (once each, in their order)."""
        return self._call("graded_start")

    def site_status(self):
        """The site's state: commissioning shifts used and left, the shift open now, the
        live deployment's progress."""
        return self._call("site_status")

    def close(self):
        closer = getattr(self, "_close", None)
        if closer is not None:
            closer()


def decode_rgb(reply):
    """uint8 H x W x 3 of a frame reply."""
    import numpy as np
    from PIL import Image
    return np.asarray(Image.open(io.BytesIO(base64.b64decode(reply["rgb_png_b64"]))).convert("RGB"))


def decode_depth(reply):
    """float32 H x W depth in metres with NaN where the sensor had no reading, or None."""
    import numpy as np
    from PIL import Image
    if not reply.get("depth_png_b64"):
        return None
    d = np.asarray(Image.open(io.BytesIO(base64.b64decode(reply["depth_png_b64"]))), dtype=np.float32)
    out = d * float(reply.get("depth_unit_m", 0.001))
    out[d == float(reply.get("depth_invalid", 0))] = np.nan
    return out


def decode_frame(reply):
    """(rgb uint8 H x W x 3, depth float32 H x W metres with NaN where invalid / None)."""
    return decode_rgb(reply), decode_depth(reply)


def connect_stdio():
    """Bind the wire to the original stdin / stdout; afterwards file descriptor 1 and
    sys.stdout both point at stderr (prints and native writes never reach the wire)."""
    wire_out = os.dup(1)
    os.dup2(2, 1)                      # fd 1 -> stderr: native code's writes leave the wire alone
    wire_in = os.dup(0)
    out = os.fdopen(wire_out, "w", buffering=1)
    inp = os.fdopen(wire_in, "r", buffering=1)
    sys.stdout = sys.stderr

    def send(text):
        out.write(text)
        out.flush()

    def recv():
        return inp.readline()

    return Cell(send, recv)


def connect_site(path=None):
    """A connection to the site facility (a Cell)."""
    return connect_commissioning(None, path)


def connect_commissioning(site=None, path=None):
    """A connection to the site (a Cell): a commissioning shift is started by
    `reset(site)` (done here when `site` is given)."""
    import socket
    path = path or COMMISSION_SOCKET
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.connect(path)
    except OSError as e:
        sock.close()
        raise CellError("unreachable", "the site is not reachable at %s (%s)" % (path, e))
    rf = sock.makefile("r", encoding="utf-8", newline="\n")
    wf = sock.makefile("w", encoding="utf-8", newline="\n")

    def pending_event():
        """The service's last line before it closed the connection, if it sent one (shift_over)."""
        try:
            sock.settimeout(2.0)
            line = rf.readline()
        except (OSError, ValueError):
            return None
        try:
            obj = json.loads(line) if line else None
        except ValueError:
            return None
        return obj if isinstance(obj, dict) and obj.get("event") else None

    def send(text):
        try:
            wf.write(text)
            wf.flush()
        except OSError as e:
            ev = pending_event()
            if ev is not None and ev.get("event") == "shift_over":
                raise CellError("shift_over", "the commissioning shift is over (%s)" % ev.get("reason"))
            raise CellError("closed", "the commissioning service closed the connection (%s)" % e)

    def recv():
        try:
            return rf.readline()
        except OSError:
            return ""

    def close():
        for f in (wf, rf):
            try:
                f.close()
            except OSError:
                pass
        sock.close()

    cell = Cell(send, recv)
    cell._close = close
    if site is not None:
        cell.reset(site)
    return cell


def launcher_argv(python, lib_dir, program_dir, module=PROGRAM):
    """argv of the program: the client launcher `python -B -E -s -c <bootstrap> <lib_dir> <module>` (the program's
    `sort` module). No shell script of the folder is run."""
    return [python] + PYTHON_FLAGS + ["-c", BOOTSTRAP, lib_dir, module]


def main(argv=None):
    """Launcher: import sort.py (or the named module) from the current directory and
    run solve(cell)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    module = argv[0] if argv else PROGRAM
    cell = connect_stdio()
    sys.path.insert(0, os.getcwd())
    code = 0
    try:
        mod = __import__(module)
        getattr(mod, "solve")(cell)
    except CellError as e:
        print("[sort] cell error: %s" % e, file=sys.stderr)
        code = 2
    except Exception:  # noqa: BLE001
        traceback.print_exc(file=sys.stderr)
        code = 1
    finally:
        try:
            cell.finish()
        except Exception:  # noqa: BLE001
            pass
    return code


if __name__ == "__main__":
    sys.exit(main())
