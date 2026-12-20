"""Token check and synchronized plant readings for the reference only."""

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



def reference_observation(obs, plant):
    """Associate a camera reading with its exposure time and true slew bounds."""
    return dict(obs, truth={
        "latency": int(plant["cam_latency"]),
        "loaded_min": float(plant["a_max"] * min(plant["a_loaded"])),
    })
