"""Token check and exposure synchronization for the reference only."""

from collections import deque
import hashlib
import os
from pathlib import Path
import stat

TOKEN_SHA = Path(__file__).resolve().parent / "hidden" / "oracle_token.sha256"


def oracle_token_ok(submission):
    try:
        root = os.open(submission, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open(".oracle_token", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
            with os.fdopen(fd, "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    return False
                data = stream.read(257)
        finally:
            os.close(root)
    except OSError:
        return False
    return (len(data) <= 256 and len(data.strip()) == 64
            and hashlib.sha256(data.strip()).hexdigest() == TOKEN_SHA.read_text().strip())


class ExposureHistory:
    """Align encoder readings with the actual depth exposure, once per real period."""

    def __init__(self, sim):
        self.history = deque(maxlen=sim.CAM_LATENCY + 1)
        self.accelerations = (sim.A_MAX, sim.A_MAX_LOADED)

    def attach(self, period, obs):
        self.history.append((period, obs["q"]))
        captured, joints = self.history[0] if obs["depth"] is not None else (None, None)
        return dict(obs, truth={"capture_period": captured, "capture_q": joints,
                                "braking_limits": self.accelerations})
