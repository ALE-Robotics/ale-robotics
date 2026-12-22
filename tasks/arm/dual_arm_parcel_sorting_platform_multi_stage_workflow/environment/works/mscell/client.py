"""Client of the works' assembly cell (`cell.sock`) and of its practice cell (`practice.sock`): it needs the Python
standard library and numpy (PIL decodes the PNG frames when it is installed, the client's own decoder otherwise).

    from mscell_client import connect, decode_frame
    cell = connect()                              # the graded cell: /run/msworks/cell.sock
    practice = connect(practice=True)             # the practice cell: /run/msworks/practice.sock (the same calls)
    print(cell.status())                          # the kit on the bench, the run's state, budgets used and left
    cell.start()                                  # once per kit: the run begins (it lives in the cell, not in this connection)
    info = cell.describe()                        # robots "left" / "right", cameras, budgets, safety limits
    rgb, depth_m = decode_frame(cell.get_camera("top"))    # also "wrist_left", "wrist_right"
    st = cell.get_state()                         # st["robots"]["left"]: q, dq, cmd_q, gripper_width, tcp_pos, tcp_quat, wrench, ...
    cell.set_control("left", "cartesian", 0.35)   # only what you give changes: set_control("left", stiffness_scale=0.5)
    cell.command("left", tcp_pos=[...], tcp_quat=[w, x, y, z], width=0.08)
    r = cell.step(20)                             # 20 x 10 ms; r["events"]: only "safety:..." and "episode_over"
    rep = cell.finish()                           # the works inspect: rep["report"] = passed and the failed items
    practice.inspect()                            # in a practice run: per mate its state and times, safety events, ...

A reply carrying "error" raises CellError(code, detail) (the codes: given/assembly/api.md). A dropped connection loses
nothing: connect again and go on.
"""
import base64
import json
import socket
import struct
import zlib

__all__ = ["Cell", "CellError", "connect", "decode_frame", "decode_png", "SOCKETS"]

# the two sockets of the cell (the works' run folder)
SOCKETS = {"cell": "/run/msworks/cell.sock", "practice": "/run/msworks/practice.sock"}


class CellError(RuntimeError):
    def __init__(self, code, detail=""):
        RuntimeError.__init__(self, "%s: %s" % (code, detail) if detail else str(code))
        self.code, self.detail = code, detail


class Cell(object):
    def __init__(self, sock):
        self._sock = sock
        self._f = sock.makefile("rwb")
        self._id = 0

    def close(self):
        try:
            self._f.close()
            self._sock.close()
        except OSError:
            pass

    def _call(self, method, **params):
        self._id += 1
        self._f.write((json.dumps({"id": self._id, "method": method, "params": params}) + "\n").encode("utf-8"))
        self._f.flush()
        while True:
            line = self._f.readline()
            if not line:
                raise CellError("closed", "the cell closed the connection")
            reply = json.loads(line.decode("utf-8"))
            if reply.get("id") in (self._id, None):
                break
        if "error" in reply:
            raise CellError(reply["error"], reply.get("detail", ""))
        return reply.get("result")

    def status(self):
        return self._call("status")

    def ping(self):
        return self._call("ping")

    def help(self):
        return self._call("help")

    def start(self):
        return self._call("start")

    def describe(self):
        return self._call("describe")

    def get_state(self):
        return self._call("get_state")

    def set_control(self, robot, mode=None, stiffness_scale=None):
        """the robot's control mode ("joint" or "cartesian") and stiffness scale: only what you give is sent and
        changed (an absent one keeps the robot's current value)"""
        p = {"robot": str(robot)}
        if mode is not None:
            p["mode"] = str(mode)
        if stiffness_scale is not None:
            p["stiffness_scale"] = float(stiffness_scale)
        return self._call("set_control", **p)

    def command(self, robot, q=None, tcp_pos=None, tcp_quat=None, width=None):
        p = {"robot": str(robot)}
        if q is not None:
            p["q"] = [float(v) for v in q]
        if tcp_pos is not None:
            p["tcp_pos"] = [float(v) for v in tcp_pos]
        if tcp_quat is not None:
            p["tcp_quat"] = [float(v) for v in tcp_quat]
        if width is not None:
            p["width"] = float(width)
        return self._call("command", **p)

    def step(self, n_ticks=1):
        return self._call("step", n_ticks=int(n_ticks))

    def get_camera(self, name="top", depth=True, encoding="png"):
        """one frame; encoding "png" (PNG RGB + 16-bit PNG depth in mm) or "zlib" (raw pixels, zlib)"""
        return self._call("get_camera", name=str(name), depth=bool(depth), encoding=str(encoding))

    def inspect(self):
        """the practice cell: the practice run's state report (after its end, its end report); the graded cell
        answers graded_run"""
        return self._call("inspect")

    def finish(self):
        return self._call("finish")


def connect(path=None, timeout_s=None, practice=False):
    """a connection to the graded cell (`cell.sock`), or with practice=True to the practice cell (`practice.sock`); a
    `path` names the socket itself"""
    if path is None:
        path = SOCKETS["practice" if practice else "cell"]
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout_s)
    s.connect(path)
    return Cell(s)


def _unfilter(raw, w, h, bpp):
    import numpy as np
    stride = w * bpp
    out = np.zeros((h, stride), np.uint8)
    prev = np.zeros(stride, np.int32)
    pos = 0
    for y in range(h):
        ft = raw[pos]
        line = np.frombuffer(raw, np.uint8, stride, pos + 1).astype(np.int32)
        pos += 1 + stride
        if ft == 0:
            cur = line
        elif ft == 2:
            cur = (line + prev) & 0xFF
        else:
            cur = np.zeros(stride, np.int32)
            for x in range(stride):
                a = cur[x - bpp] if x >= bpp else 0
                b = prev[x]
                c = prev[x - bpp] if x >= bpp else 0
                if ft == 1:
                    p = a
                elif ft == 3:
                    p = (a + b) >> 1
                else:
                    pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                    p = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[x] = (line[x] + p) & 0xFF
        out[y] = cur
        prev = cur
    return out


def decode_png(data):
    """numpy array of a non-interlaced PNG: 8-bit RGB / RGBA / grey or 16-bit grey (H x W [x C])"""
    import numpy as np
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, hdr = 8, [], None
    while pos < len(data):
        n, typ = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if typ == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif typ == b"IDAT":
            idat.append(body)
        elif typ == b"IEND":
            break
    w, h, depth, ctype, _c, _f, inter = hdr
    if inter:
        raise ValueError("interlaced PNG")
    ch = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
    bpp = ch * (depth // 8)
    raw = zlib.decompress(b"".join(idat))
    px = _unfilter(raw, w, h, bpp)
    if depth == 16:
        b = px.reshape(h, w * ch, 2)
        v = ((b[..., 0].astype(np.uint16) << 8) | b[..., 1].astype(np.uint16)).reshape(h, w, ch)
        return v[..., 0] if ch == 1 else v
    a = px.reshape(h, w, ch)
    return a[..., 0] if ch == 1 else a


def _png(data):
    try:
        import io
        from PIL import Image
        import numpy as np
        return np.asarray(Image.open(io.BytesIO(data)))
    except ImportError:
        return decode_png(data)


def decode_frame(reply):
    """(rgb uint8 H x W x 3, depth float32 H x W in metres with NaN where the sensor reported nothing / None); a frame
    asked for with encoding "zlib" (raw pixels, zlib-compressed: the fast one to decode with numpy alone) or "png" """
    import numpy as np
    if reply.get("format") == "zlib":
        h, w = int(reply["height"]), int(reply["width"])
        rgb = np.frombuffer(zlib.decompress(base64.b64decode(reply["rgb_zlib_b64"])), np.uint8).reshape(h, w, 3)
        depth = None
        if reply.get("sensor_depth_u16_mm_zlib_b64"):
            d = np.frombuffer(zlib.decompress(base64.b64decode(reply["sensor_depth_u16_mm_zlib_b64"])), "<u2").reshape(h, w).astype(np.float32)
            depth = d * float(reply.get("depth_unit_m", 0.001))
            depth[d == float(reply.get("depth_invalid_value", 0))] = np.nan
        return rgb, depth
    rgb = _png(base64.b64decode(reply["rgb_png_b64"]))[..., :3]
    depth = None
    if reply.get("sensor_depth_u16_mm_b64"):
        d = _png(base64.b64decode(reply["sensor_depth_u16_mm_b64"])).astype(np.float32)
        depth = d * float(reply.get("depth_unit_m", 0.001))
        depth[d == float(reply.get("depth_invalid_value", 0))] = np.nan
    return rgb, depth
