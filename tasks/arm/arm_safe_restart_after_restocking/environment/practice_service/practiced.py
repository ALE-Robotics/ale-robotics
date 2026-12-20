"""Run fixed development shifts in a separate account. Only public observations cross the socket."""
import json
import math
import os
from pathlib import Path
import pwd
import socket
import struct
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import restartsim as rs  # noqa: E402
from seeds import seed_rng  # noqa: E402

RUNTIME = Path("/run/restartlab")
ADDRESS = RUNTIME / "practice.sock"
MAX_TRIALS = 10
LIMIT = 1 << 20


class ProtocolError(Exception):
    pass


def exchange(stream, request):
    """Use the same serialization and the same per-request deadline for reset and act."""
    data = (json.dumps(request) + "\n").encode()
    started = time.monotonic()
    stream.write(data)
    stream.flush()
    reply = stream.readline(LIMIT + 1)
    if (len(reply) > LIMIT or not reply.endswith(b"\n") or time.monotonic() - started > 2.0):
        raise ProtocolError
    decoded = json.loads(reply.decode("utf-8"))
    if not isinstance(decoded, dict):
        raise ProtocolError
    return decoded


def shift(row, seed, quota, request):
    """Apply the first or second action according to the independently drawn order."""
    scene = dict(row["scene"], _person_vary=False, _quota=quota)
    rng = seed_rng(entropy=(seed << 8) | 1)
    prober = rs.Prober(scene, rs.np.random.default_rng([seed, 101]))
    latest = {}
    states = {}

    def remember(_step, _obs, _action, info):
        latest["info"] = info

    def act(obs):
        answer = request({"type": "act", "t": int(obs["t"]), "obs": obs})
        action = answer.get("action")
        if type(action) not in (int, float) or not math.isfinite(action) or not 0 <= action <= 1:
            raise ProtocolError
        return float(action)

    def guard(obs):
        if rng.random() < 0.05 and prober.is_site(latest.get("info", {}), obs):
            state = states.get(obs["depth_tick"])
            if state is not None:
                tip = rs.tool_tip(rs.np.asarray(obs["q"]), rs.DH_NOM)
                second = prober.perturbed(obs, state, tip[:2])
                if second is not None:
                    if rng.random() < 0.5:
                        act(second)
                        return act(obs)
                    real = act(obs)
                    act(second)
                    return real
        return act(obs)

    if request({"type": "reset"}).get("ok") is not True:
        raise ProtocolError
    result = rs.run_episode(guard, scene, seed, record=remember, render_states=states)
    return sum(t <= rs.SHIFT_S + 1e-9 for t in result.get("credit_t", []))


def reserve():
    # One server handles requests in sequence. An interrupted shift also consumes a trial.
    for trial in range(MAX_TRIALS):
        try:
            (RUNTIME / f"trial-{trial}").touch(mode=0o600, exist_ok=False)
            return True
        except FileExistsError:
            continue
    return False


def serve(stream, rows):
    first = stream.readline(513)
    if not first.endswith(b"\n") or len(first) > 512:
        raise ProtocolError
    start = json.loads(first.decode("utf-8"))
    if not isinstance(start, dict) or set(start) != {"episode", "seed"}:
        raise ProtocolError
    index, supplied = start["episode"], start["seed"]
    if type(index) is not int or not 0 <= index < len(rows):
        raise ProtocolError
    if supplied is not None and (type(supplied) is not int or not 0 <= supplied < 2**63):
        raise ProtocolError
    if not reserve():
        stream.write(b'{"error":"practice limit reached"}\n')
        return
    row = rows[index]
    seed = row["seed"] if supplied is None else supplied
    quota = row["quota"] if supplied is None else None
    total = shift(row, seed, quota, lambda message: exchange(stream, message))
    stream.write((json.dumps({"transfers": total}) + "\n").encode())


def main():
    if os.geteuid() != pwd.getpwnam("restartlab").pw_uid:
        raise SystemExit("incorrect practice account")
    uid = pwd.getpwnam("user").pw_uid
    rows = json.loads((ROOT / "practice.json").read_bytes())
    if len(rows) != MAX_TRIALS or any(row["scene"].get("_dev_person_truth") for row in rows):
        raise SystemExit("invalid practice data")
    ADDRESS.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(ADDRESS))
        server.listen(4)
        ADDRESS.chmod(0o666)
        while True:
            conn, _ = server.accept()
            with conn:
                if struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1] != uid:
                    continue
                conn.settimeout(3.0)
                try:
                    with conn.makefile("rwb") as stream:
                        serve(stream, rows)
                except (ProtocolError, OSError, ValueError, RecursionError, OverflowError, rs.GuardAbort):
                    # An invalid or abandoned conversation closes only that connection.
                    continue


if __name__ == "__main__":
    main()
