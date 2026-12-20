"""Compare the fixed practice inputs and controller-visible requests with the grader."""
import filecmp
import hashlib
import json
import os
import sys

TASK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(TASK))))
sys.path.insert(0, TASK)
sys.path.insert(0, os.path.join(REPO, "shared"))
sys.path.insert(0, os.path.join(TASK, "review"))
SERVICE = os.path.join(TASK, "..", "environment", "practice_service")
sys.path.insert(0, SERVICE)
import restartsim as rs  # noqa: E402
from robotics_grader import ProbeLock  # noqa: E402
import verify  # noqa: E402
import practiced  # noqa: E402


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def check_identity():
    src = os.path.join(TASK, "restartsim.py")
    copies = [os.path.normpath(os.path.join(
                  TASK, "..", "environment", "sim", "restartsim.py"))]
    ok = True
    for c in copies:
        same = sha(src) == sha(c)
        ok &= same
        print("{} {} == tests/restartsim.py".format(
            "PASS" if same else "FAIL", os.path.normpath(c)))
    # kinematics.py: solution's copy == payload's, and payload's == the
    # generated extract of the sim
    import make_kinematics
    payload_kin = os.path.normpath(os.path.join(
        TASK, "..", "environment", "setup", "payload", "docs",
        "kinematics.py"))
    solution_kin = os.path.join(TASK, "..", "solution", "kinematics.py")
    same = sha(payload_kin) == sha(solution_kin)
    ok &= same
    print("{} solution/kinematics.py == payload docs/kinematics.py".format(
        "PASS" if same else "FAIL"))
    extract = make_kinematics.build()
    same = open(payload_kin).read() == extract
    ok &= same
    print("{} payload docs/kinematics.py == generated extract".format(
        "PASS" if same else "FAIL"))
    kit_src = os.path.join(REPO, "shared", "robotics_grader")
    kit_dst = os.path.join(TASK, "robotics_grader")
    same = all(
        filecmp.cmp(os.path.join(kit_src, f), os.path.join(kit_dst, f),
                    shallow=False)
        for f in os.listdir(kit_src) if f.endswith(".py"))
    ok &= bool(same)
    print("{} vendored robotics_grader == shared/robotics_grader".format(
        "PASS" if same else "FAIL"))
    return ok


class Observed(Exception):
    pass


def requests(row, service, count=18):
    """Collect a stationary prefix through either driver without changing the shift duration."""
    messages = []

    def capture(message):
        messages.append((json.dumps(message) + "\n").encode())
        if message["type"] == "reset":
            return {"ok": True}
        if message["t"] + 1 == count:
            raise Observed
        return {"action": 0}

    class Stationary:
        def act(self, t, obs):
            return capture({"type": "act", "t": int(t), "obs": obs})["action"]

    seed = row["seed"]
    try:
        if service:
            practiced.shift(row, seed, row["quota"], capture)
        else:
            scene = row["scene"]
            lock = ProbeLock(verify.seed_rng(entropy=(seed << 8) | 1), rate=0.05)
            prober = rs.Prober(scene, rs.np.random.default_rng([seed, 101]))
            capture({"type": "reset"})
            verify.run_episode_wire(Stationary(), lock, scene, seed, prober, row["quota"], vary=False)
    except Observed:
        return messages
    raise RuntimeError("missing stationary prefix")


def check_loop_parity():
    """Read the installed practice sources and compare each ordinary request with the verifier."""
    with open(os.path.join(SERVICE, "practice.json")) as fh:
        rows = json.load(fh)
    if len(rows) != 10 or sha(os.path.join(SERVICE, "seeds.py")) != sha(
            os.path.join(TASK, "robotics_grader", "seeds.py")):
        return False
    for row in rows:
        first = requests(row, False)
        if first != requests(row, True):
            return False
        print("matching wire prefix", row["episode"], len(first),
              hashlib.sha256(b"".join(first)).hexdigest())
    return True


def main():
    ok1 = check_identity()
    ok2 = check_loop_parity()
    ok = ok1 and ok2
    print("overall:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
