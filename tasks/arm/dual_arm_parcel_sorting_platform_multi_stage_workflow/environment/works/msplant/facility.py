"""The bench as a facility of the works service, and a plain socket server for running it outside the service.

Facility plugin (the service's interface): `FACILITY` and `start(fctx)` -> an object with `handle(method, params)`,
`close()` and `session_end()`. The bench serves the robot-description stage (4) and the control stage (5).

- The unit: found only through the record's sealed asbuilt/current.json (`gate04.unit_dir_of`); until the works have
  made it every call is answered `manufacturing`. The facility process may start before that.
- Stages: the open stage is read from the works' status on every call, so the control stage's budgets apply from the
  call after it opens (each stage counts its own).
- The bench's state (budgets, the robot, the noise streams' positions) is saved after every call into the robot-
  description stage's state folder and restored when the facility starts again; an acceptance run that was in
  progress when the facility died is not resumed (the works make that attempt void).
- The acceptance run (stage 5): the job list of the next attempt number is the one the works drew when the stage
  opened (sealed); `acceptance_start` takes it, then charges the attempt (`fctx.charge`), and checks the charged
  number is the one the list was drawn for (else a fault of the works). `acceptance_finish`, a run-ending event or the
  session's end report the gate (`fctx.report`). The works' own wall guard reports a fault, never a result.

- The reference solution's two calls (opened only by the token whose sha256 is the hidden file `oracle_token.sha256`
  of the works' hidden folder; a token that does not match is answered exactly as an unknown argument, by the
  bench's own `bad_params` reply, and nothing is charged or started):
  `describe` with the token: the describe reply plus `reference_description`, the files of the reference
  description of the unit on the bench in the hand-in form (robot.xml, calibration.json and the meshes the model
  reads, each zlib-compressed and base64-coded, with their sha256); the issue is sealed at
  plant/reference_description.json, which gate 04 copies into its private record.
  `acceptance_start` with the token (control stage): the works' reference controller (`refctl`) runs a whole
  acceptance run inside the bench, charged and judged like any other; the reply is the run's
  {attempt, jobs, passed, failed_items}. Every run's start is sealed at plant/control_run_<attempt>.json with its
  `privileged` mark, which the gate's private record carries too.

`serve(sock_path, handler)`: one JSON object per line, {"id", "method", "params"} -> {"id", "result"} or
{"id", "error", "detail"}; one connection at a time; for tests and tools.
"""
import base64
import hashlib
import hmac
import json
import os
import socket
import time
import zlib

# every request the bench serves (the bench's own dispatch, `bench.PARAMS`), and of them the polls: the requests that
# move nothing and spend nothing of the stage's budgets but the call that every request counts. `describe` (the
# bench's fixed data) is a poll of the works for every facility. `get_state` reads the robot's state and sends nothing
# to it; like every request it counts one call of the stage's call budget, and its reply's torque figures carry the
# reading noise drawn from the bench's torque-noise stream (the stream every state reply reads, `step`'s too): its
# noise draw moves that stream on and changes nothing else. Every other request asks for something: `step` and
# `home` move the robot, `attach_weight` loads it, `measure_tool` spends a tracker reading of the stage's budget and
# draws the tracker's noise, and the acceptance calls start, advance and end the stage's judged run. Sent to a held
# bench, a poll starts nothing; a request outside METHODS is answered `unknown_method` (no move). PRINTABLE_POLLS:
# the polls the works' manual prints for the engineer (all of them: each is a request of the bench's own wire).
METHODS = ("describe", "get_state", "step", "measure_tool", "attach_weight", "home", "acceptance_start", "next_job",
           "job_report", "acceptance_finish")
POLLS = ("get_state",)
PRINTABLE_POLLS = ("get_state",)
FACILITY = {"name": "bench", "stages": [4, 5], "child_entries": [],     # the bench runs no parser child
            "methods": list(METHODS), "polls": list(POLLS), "printable_polls": list(PRINTABLE_POLLS)}
STAGE_KEYS = {4: "robot-description", 5: "control"}
LINE_CAP = 1 << 20
TOKEN_PARAM = "oracle_token"
TOKEN_FILE = "oracle_token.sha256"
TOKEN_MAX_CHARS = 4096
REFERENCE_SEAL = "plant/reference_description.json"
RUN_SEAL = "plant/control_run_%d.json"
REFERENCE_FORMAT = "ms-reference-description/1"
RUN_FORMAT = "ms-bench-run/1"
MESH_PREFIX_UNIT = 'file="../bundle/meshes/'
MESH_PREFIX_HANDIN = 'file="meshes/'


def token_digest(hidden_dir):
    """The sha256 (hex) of the reference solution's token, from the works' hidden folder; None when there is none."""
    if not hidden_dir:
        return None
    p = os.path.join(str(hidden_dir), TOKEN_FILE)
    try:
        with open(p, "r", encoding="ascii") as f:
            v = f.read().strip().lower()
    except (OSError, UnicodeDecodeError):
        return None
    return v if len(v) == 64 and all(c in "0123456789abcdef" for c in v) else None


def reference_files(unit_dir):
    """{relative path: bytes} of the reference description of an unpacked unit in the hand-in form: the unit's
    truth/robot.xml with its meshes read from meshes/ beside it, truth/calibration.json, and those meshes."""
    with open(os.path.join(unit_dir, "truth", "robot.xml"), "r", encoding="utf-8") as f:
        xml = f.read()
    rels = []
    pos = 0
    while True:
        i = xml.find(MESH_PREFIX_UNIT, pos)
        if i < 0:
            break
        j = xml.find('"', i + len(MESH_PREFIX_UNIT))
        rels.append(xml[i + len(MESH_PREFIX_UNIT):j])
        pos = j
    out = {"robot.xml": xml.replace(MESH_PREFIX_UNIT, MESH_PREFIX_HANDIN).encode("utf-8")}
    if 'file="../' in out["robot.xml"].decode("utf-8"):
        raise ValueError("the unit's reference description reads a file outside its meshes")
    with open(os.path.join(unit_dir, "truth", "calibration.json"), "rb") as f:
        out["calibration.json"] = f.read()
    root = os.path.realpath(os.path.join(unit_dir, "bundle", "meshes"))
    for rel in sorted(set(rels)):
        p = os.path.realpath(os.path.join(root, rel))
        if not p.startswith(root + os.sep) or os.path.isabs(rel) or ".." in rel.split("/"):
            raise ValueError("a mesh of the reference description lies outside the unit's meshes")
        with open(p, "rb") as f:
            out["meshes/" + rel] = f.read()
    return out


def _utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def unit_dir_of(fctx):
    """The unit through the one way in (`unit.open_unit`: the completed folder of the works' cache, which stays for
    the facility's life): NoUnitYet while nothing is sealed, UnitError on any other failure."""
    from .unit import open_unit
    with open_unit(fctx) as d:
        return d


def _stages(fctx):
    st = fctx.status()
    out = {}
    for s in (st.get("stages") or []) if isinstance(st, dict) else []:
        if s.get("n") in STAGE_KEYS:
            out[s["n"]] = s
    return out


class BenchFacility:
    def __init__(self, fctx):
        self.fctx = fctx
        self.bench = None
        self.n = None
        self.jobs_lists = None
        self.busy_detail = None
        self.token_sha256 = token_digest(getattr(fctx, "hidden_dir", None))
        self._privileged_next = False
        self._reference = None

    def _token_ok(self, token):
        """Whether `token` is the reference solution's (its sha256 against the hidden digest; the digest is computed
        for every string, so that a match and a mismatch take the same time)."""
        if not isinstance(token, str) or len(token) > TOKEN_MAX_CHARS:
            return False
        got = hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()
        return bool(self.token_sha256) and hmac.compare_digest(got, str(self.token_sha256))

    # ------------------------------------------------------------------ lazy start
    def _ensure(self, stages):
        if self.bench is not None:
            return None
        from .bench import Bench
        from .unit import NoUnitYet, UnitError
        if any(bool(s.get("manufacturing")) for n, s in stages.items() if n == 4):
            return {"error": "manufacturing", "detail": "the works are still making the robot: try again shortly"}
        try:
            unit_dir = unit_dir_of(self.fctx)
        except NoUnitYet as exc:
            self.busy_detail = str(exc)
            return {"error": "manufacturing", "detail": "the works are still making the robot: try again shortly"}
        except UnitError as exc:
            self._fault("the unit could not be opened: %s" % str(exc)[:160])
            return {"error": "works_fault", "detail": "a fault of the works: try again"}
        self.unit_dir = unit_dir
        with open(os.path.join(unit_dir, "unit.json"), "r", encoding="utf-8") as f:
            self.unit_sha = json.load(f).get("kit_sha256")
        key = self.fctx.draw_keyed("plant/bench", ["bench", str(self.unit_sha)], 32)
        sd = self.fctx.state_dir("robot-description")
        self.bench = Bench(os.path.join(unit_dir, "bundle"), key, "robot-description",
                           record_path=os.path.join(sd, "bench_record.json"),
                           state_path=os.path.join(sd, "bench_state.json"), acceptance_factory=self._factory)
        if self.bench.restored:
            self.fctx.log(event="bench_restored", t_s=self.bench.plant.time_s())
        return None

    def _jobs_for(self, attempt):
        if self.jobs_lists is None:
            from .gate05 import JOBS_FORMAT, JOBS_SEAL
            try:
                rec = self.fctx.seal_read(JOBS_SEAL)
            except Exception:  # not drawn yet
                rec = None
            if not isinstance(rec, dict) or rec.get("format") != JOBS_FORMAT:
                return None
            self.jobs_lists = rec.get("lists") or {}
        return self.jobs_lists.get(str(int(attempt)))

    def _factory(self):
        from .bench import BenchError
        from .gate05 import Acceptance
        fctx = self.fctx

        def prepare():
            st5 = _stages(fctx).get(5) or {}
            if st5.get("manufacturing"):
                raise BenchError("manufacturing", "the works are still drawing the acceptance jobs: try again shortly")
            a = int(st5.get("attempts_used") or 0) + 1
            jobs = self._jobs_for(a)
            if jobs is None:
                raise BenchError("manufacturing", "the works are still drawing the acceptance jobs: try again shortly")
            return a, jobs

        def on_start(expected):
            from msworks.facility_host import FacilityRefused
            try:
                a = int(fctx.charge(5, {"facility": "bench", "drawn_for": expected})["attempt"])
            except FacilityRefused as exc:
                raise BenchError(exc.code, exc.detail)
            if a != expected:
                self._fault("the charged attempt %d is not the one its jobs were drawn for (%s)" % (a, expected))
                raise BenchError("works_fault", "a fault of the works: the attempt is void; try again")
            self._seal_run(a, acc.privileged)
            return a

        def on_finish(result):
            fctx.report(5, acc.attempt, result)

        def on_fault(why):
            self._fault(why)
        acc = Acceptance(prepare=prepare, on_start=on_start, on_finish=on_finish, on_fault=on_fault)
        acc.privileged = bool(self._privileged_next)
        return acc

    def _seal_run(self, attempt, privileged):
        """The sealed start record of an acceptance run (the record of the run's privileged mark)."""
        rec = {"format": RUN_FORMAT, "n": int(attempt), "privileged": bool(privileged), "started_utc": _utc(),
               "unit_kit_sha256": getattr(self, "unit_sha", None), "unit_sha256": self._unit_tar_sha()}
        self.fctx.seal_write(RUN_SEAL % int(attempt), rec)

    def _unit_tar_sha(self):
        try:
            from .unit import read_current
            return read_current(self.fctx.seal_read).get("sha256")
        except Exception:  # noqa: BLE001 - the unit is open, its pointer is only repeated here
            return None

    def _fault(self, why):
        fault = getattr(self.fctx, "fault", None)
        if callable(fault):
            try:
                fault("facility_internal", why)
                return
            except (TypeError, ValueError):
                pass
        call = getattr(self.fctx, "_call", None)
        if callable(call):
            call({"op": "fault", "code": "facility_internal", "why": str(why)[:200]})

    # ------------------------------------------------------------------ the reference solution's calls
    def _privileged(self, method, params):
        """The reply of a call that carries the matching token, or None when the call is not one of the two (the
        bench then answers the token as the unknown argument it is to everyone else)."""
        if not isinstance(params, dict) or TOKEN_PARAM not in params or not self._token_ok(params.get(TOKEN_PARAM)):
            return None
        rest = {k: v for k, v in params.items() if k != TOKEN_PARAM}
        if rest:
            return None
        if method == "describe":
            return self._reference_description()
        if method == "acceptance_start" and self.n == 5:
            return self._reference_control()
        return None

    def _reference_description(self):
        out = self.bench.handle("describe", {})
        if not isinstance(out, dict) or "error" in out:
            return out
        if self._reference is None:
            files = reference_files(self.unit_dir)
            self._reference = {
                "format": REFERENCE_FORMAT, "encoding": "zlib+base64", "unit_sha256": self._unit_tar_sha(),
                "files": {k: base64.b64encode(zlib.compress(v, 6)).decode("ascii") for k, v in sorted(files.items())},
                "sha256": {k: hashlib.sha256(v).hexdigest() for k, v in sorted(files.items())},
                "bytes": int(sum(len(v) for v in files.values()))}
        try:
            seen = self.fctx.seal_read(REFERENCE_SEAL)
        except Exception:  # noqa: BLE001 - nothing issued yet
            seen = None
        issued = list((seen or {}).get("issued") or [])[-49:] if isinstance(seen, dict) else []
        issued.append({"utc": _utc(), "stage": self.bench.stage_key, "unit_sha256": self._reference["unit_sha256"],
                       "robot_xml_sha256": self._reference["sha256"]["robot.xml"],
                       "calibration_sha256": self._reference["sha256"]["calibration.json"]})
        self.fctx.seal_write(REFERENCE_SEAL, {"format": "ms-bench-privileged/1", "issued": issued})
        self.bench.counts["reference_description"] = self.bench.counts.get("reference_description", 0) + 1
        self.bench.save()
        return dict(out, reference_description=self._reference)

    def _reference_control(self):
        from .refctl import Reference, StartRefused
        self._privileged_next = True
        try:
            ref = Reference(self.unit_dir, self.bench.handle)
            fin, log = ref.run(start=lambda: self.bench.handle("acceptance_start", {}))
        except StartRefused as exc:
            return exc.reply
        except Exception as exc:  # noqa: BLE001 - the works' own controller failed: never the agent's result
            if self.bench.in_acceptance():
                self._fault("the reference controller failed during the run: %s" % str(exc)[:120])
                return {"error": "works_fault", "detail": "a fault of the works: the attempt is void; try again"}
            self.fctx.log(event="reference_control_failed", why=str(exc)[:160])
            return {"error": "works_fault", "detail": "a fault of the works: try again"}
        finally:
            self._privileged_next = False
        acc = self.bench.acceptance
        sc = getattr(acc, "result", None) or {}           # the run's own judgement (also when an event ended it)
        return {"attempt": getattr(acc, "attempt", None), "jobs": len(getattr(acc, "jobs", None) or []),
                "passed": bool(sc.get("passed")), "failed_items": list(sc.get("failed") or []) if not sc.get("passed")
                else [], "run_ended": getattr(acc, "run_end", None)}

    # ------------------------------------------------------------------ calls
    def handle(self, method, params):
        if not isinstance(method, str) or not isinstance(params, (dict, type(None))):
            return {"error": "bad_params", "detail": "a request is a method name and an object of parameters"}
        stages = _stages(self.fctx)
        err = self._ensure(stages)
        if err is not None:
            return err
        open_n = [n for n, s in stages.items() if s.get("state") == "open"]
        n = max(open_n) if open_n else (self.n or 4)
        if n != self.n:
            self.n = n
            self.bench.set_stage(STAGE_KEYS[n])
            self.bench.record_path = os.path.join(self.fctx.state_dir(STAGE_KEYS[n]), "bench_record.json")
        if method.startswith("acceptance") or method in ("next_job", "job_report"):
            if self.n != 5:
                return {"error": "forbidden", "detail": "the acceptance run belongs to the control stage"}
        if params and TOKEN_PARAM in params:
            out = self._privileged(method, params)
            if out is not None:
                return out
        return self.bench.handle(method, params)

    def session_end(self):
        """The session's time is over: a run in progress is closed as it stands and reported."""
        if self.bench is not None and self.bench.in_acceptance():
            self.bench.acceptance.end_as_it_stands("session_end")
            self.bench.write_record()
            self.bench.save()

    def close(self):
        if self.bench is not None:
            self.bench.write_record()
            self.bench.save()


def start(fctx):
    return BenchFacility(fctx)


def serve(sock_path, handler, max_connections=None, ready=None):
    """Serve `handler.handle` on an AF_UNIX socket until max_connections connections have ended."""
    if os.path.exists(sock_path):
        os.unlink(sock_path)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(sock_path)
    srv.listen(1)
    if ready is not None:
        ready.set()
    served = 0
    try:
        while max_connections is None or served < max_connections:
            conn, _ = srv.accept()
            served += 1
            with conn:
                f = conn.makefile("rwb")
                while True:
                    line = f.readline(LINE_CAP + 1)
                    if not line:
                        break
                    if len(line) > LINE_CAP:
                        f.write(b'{"id": null, "error": "line_too_long", "detail": ""}\n')
                        f.flush()
                        break
                    try:
                        from .answers import loads_strict
                        req = loads_strict(line)
                        rid, method, params = req.get("id"), req.get("method"), req.get("params") or {}
                        if not isinstance(method, str) or not isinstance(params, dict):
                            raise ValueError("bad request")
                    except (ValueError, AttributeError):
                        f.write(b'{"id": null, "error": "bad_request", "detail": ""}\n')
                        f.flush()
                        continue
                    res = handler.handle(method, params)
                    if isinstance(res, dict) and "error" in res and set(res) <= {"error", "detail"}:
                        out = {"id": rid, "error": res["error"], "detail": res.get("detail", "")}
                    else:
                        out = {"id": rid, "result": res}
                    f.write((json.dumps(out, allow_nan=False) + "\n").encode("utf-8"))
                    f.flush()
    finally:
        srv.close()
