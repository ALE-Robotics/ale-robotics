"""Internal adapter for a single already-charged episode in the isolated simulator worker."""
from math import isfinite


class LiveCell:
    def __init__(self, process):
        self.process = process
        self.started = False
        self.ended = False
        self.steps = 0
        self.last = None
        self.metrics = {}

    def reset_once(self, scene, settings):
        if self.started:
            raise RuntimeError("already started")
        self.started = True
        answer = self.process.request({"cmd": "reset", "pack": scene, "config": settings}, timeout=900.0)
        self.last = answer["obs"]
        return self.last

    def step(self, action):
        if not self.started or self.last is None or self.ended or self.steps >= 20000:
            raise RuntimeError("episode unavailable")
        reply = self.process.request({"cmd": "step", "action": action}, timeout=600.0)
        if "error" in reply:
            raise ValueError("invalid action")
        self.steps += 1
        self.last = reply["obs"]
        self.ended = bool(self.last["ended"]) or self.steps >= 20000
        return self.last

    def finish_for_record(self):
        if self.last is None:
            raise RuntimeError("episode unavailable")
        self.ended = True
        record = self.process.request({"cmd": "score", "final": True}, timeout=120.0)["score"]
        credit = record["credit"]
        self.metrics = {"frames": record.get("frames", 0), "protective_stops": record.get("protective_stops", 0),
                        "condemned": int(bool(record.get("condemned"))),
                        **{k: len(record.get(k, [])) for k in ("stripped", "dropped", "yielded", "sheared")}}
        if type(credit) not in (float, int) or not isfinite(credit) or not 0 <= credit <= 1:
            raise RuntimeError("invalid cell credit")
        return credit
