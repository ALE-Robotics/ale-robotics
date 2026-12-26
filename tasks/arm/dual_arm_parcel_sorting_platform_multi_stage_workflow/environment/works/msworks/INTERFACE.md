# msworks: the interface for plugin authors and for the task's verifier

## 1. The configuration (`ms-works-config/1`, one JSON file)

`make_config.py` writes the task's configuration from the table of module names (section 9). Its shape:

```json
{
  "format": "ms-works-config/1",
  "task": "<the task's name>",
  "session_s": 86400, "close_margin_s": 900, "gate_end_margin_s": 300, "live_min_left_s": 10800,
  "stages": [
    {"n": 1, "key": "requirements", "title": "...", "module": "<pkg>.<gate01>", "feedback": "published",
     "attempts": 40, "charge": "submit"},
    {"n": 2, "key": "hardware-design", "title": "...", "module": "<pkg>.<gate02>", "feedback": "published",
     "attempts": 40, "max_passes": 3, "charge": "submit", "charge_next_on_pass": true},
    {"n": 3, "key": "assembly", "title": "...", "module": "<pkg>.<gate03>", "feedback": "hidden",
     "attempts": 3, "charge": "kit", "facility": "cell"},
    {"n": 4, "key": "robot-description", "title": "...", "module": "<pkg>.<gate04>", "feedback": "hidden",
     "attempts": 3, "charge": "submit", "facility": "bench"},
    {"n": 5, "key": "control", "title": "...", "module": "<pkg>.<gate05>", "feedback": "hidden",
     "attempts": 3, "charge": "facility", "facility": "bench"},
    {"n": 6, "key": "environment", "title": "...", "module": "<pkg>.<gate06>", "feedback": "hidden",
     "attempts": 3, "charge": "submit"},
    {"n": 7, "key": "behavior", "title": "...", "module": "<pkg>.<gate07>", "feedback": "hidden",
     "attempts": 1, "charge": "mode", "facility": "site", "deployment": true, "pass_at": 0.5}
  ],
  "facilities": [
    {"name": "cell", "socket": "cell.sock", "module": "<pkg>.<cell>", "stages": [3]},
    {"name": "bench", "socket": "bench.sock", "module": "<pkg>.<bench>", "stages": [4, 5]},
    {"name": "site", "socket": "site.sock", "module": "<pkg>.<site>", "stages": [7]}
  ],
  "accounts": {"service": "msworks", "agent": "user", "child": "msparse"},
  "paths": {"run_dir": "/run/msworks", "state_dir": "/var/lib/msworks", "hidden_copy": "/var/lib/msworks-hidden",
            "child_root": "/var/lib/msworks-child", "snap_work": "/var/lib/msworks-work",
            "handin": "/home/user/handin", "works": "/home/user/works",
            "secret_file": "<relative to this file>", "hidden_dir": "<relative to this file>"},
  "python": "<the image's interpreter for facilities and children>",
  "plugin_path": ["<folders, relative to this file, put on sys.path>"],
  "child_programs": [null],
  "assets": {"<key>": "<an asset folder of the works: absolute, or relative to this file>"},
  "child_env": {"PYTHONDONTWRITEBYTECODE": "1", "OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256",
                "NPY_DISABLE_CPU_FEATURES": "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL",
                "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                "NUMEXPR_NUM_THREADS": "1", "VECLIB_MAXIMUM_THREADS": "1", "MALLOC_ARENA_MAX": "2"},
  "child_limits": {"nofile": 256, "fsize_bytes": 1073741824, "nproc": 64, "out_max_bytes": 268435456,
                   "out_max_files": 5000, "max_mem_bytes": 17179869184, "max_timeout_s": 3600, "cpu_s": 600},
  "freeze_caps": {"max_bytes": 419430400, "max_files": 5000, "max_entries": 20000, "max_depth": 16},
  "stage_budget_bytes": 4294967296,
  "gate_timeout_s": 7200, "hook_timeout_s": 3600, "hook_reply_wait_s": 5,
  "facility_max_starts": 12, "facility_quiet_deaths": 5, "max_restarts": 10, "session_grace_s": 60,
  "delivery_timeout_s": 600, "delivery_retry_s": 30,
  "handin_access": "parser_only", "child_write_confinement": "best_effort",
  "score": {"deployment_weight": 0.5, "q_tolerance": 0.02}
}
```

Stage fields: `charge` says how an attempt is charged: `submit` (each submit charges the next attempt and runs
`run_gate` on the frozen hand-in), `kit` (an attempt is a kit: charged when the stage opens after the previous stage's
pass, on every later pass (release) of that stage when it has `charge_next_on_pass`, by `order_kit`, and as the
replacement of a void kit, charged like every other kit (what is free is the void); the facility reports the gate), `facility` (the facility charges an attempt when
its graded run starts, `fctx.charge`), `mode` (the deployment: `declare_mode` first; `program` freezes the hand-in as
attempt 1, graded after the session; `live` lets the facility charge attempt 1 and report the gate). `attempts: null`
= unlimited (40 is the task's cap of reviews). `max_passes > 1` lets a passed stage take further submits
(re-releases) while the next stage has not passed. `feedback: published` returns every item with its text and `q`;
`hidden` returns `passed` and the ids of the failed items only (ids declared in `GATE["items"]`).
Optional: `retain` (`passes_and_last_failure`, the default of a published stage, or `all`, section 7), `hooks`
(more modules whose `on_open` / `on_kit` run after the stage module's own, in order), `budget_bytes` (this stage's
archive budget instead of `stage_budget_bytes`), `required` (relative paths a submit must hold, instead of
`GATE["required"]`), `pass_at` (the deployment: the progress record shows it passed at `q >= pass_at`).
Time limits: every gate the works run on a submit (`charge: submit`) states its own wall limit `GATE["timeout_s"]`
(a module without it does not load: the service refuses to start, `make_config.py` lists it as a problem);
`gate_timeout_s` is only the works' ceiling of any gate's limit. A submit that runs a gate is refused uncharged
(`too_late_for_gate`) unless the gate's wall limit plus `gate_end_margin_s` fits before `session_s`, also when the time
runs out during the submit's own freeze; `status()` prints each such stage's `gate_limit_s` and `submit_until_s`
(the last session time a submit is taken).
`child_env` (written by `make_config.py`): the thread pools of OpenMP, OpenBLAS and MKL at one thread by default (a
pool sized per core can use up a child's address space on a large host; the gates' numbers stay the same on every
host). `child_limits.cpu_s`: the CPU limit of a child whose gate states none (it does not follow the wall guard).
`facility_quiet_deaths`, `facility_max_starts`, `max_restarts`: section 3.
`assets` (key: letters, digits and `_.-`): the works' asset folders a parser child may open by name, e.g.
`{"cell_arm_model": "/opt/msworks-assets/panda"}` (`make_config.py --asset KEY=FOLDER`); a declaration names a file of
one as `{"asset": <key>, "path": <rel>}` (section 15). Never rerooted by `--dev-root`. Each must be readable by the
parser account by name in the session (the install contract below, root row `install_contract_by_name`); the verifier
gives that account a named read entry on each as on the package roots (section 6, `verify.lock_inputs`).
`child_write_confinement`: `best_effort` (a parser child's writes are confined to its job folder by a Landlock rule set
where the kernel offers one; the service start lists `child_write_confinement` among the skipped steps where it does
not), `required` (a child is not run without it: exit 97, a fault of the works) or `off`.
A module name `MISSING:<name>` is a placeholder `make_config.py` writes for a module that is not built yet: the
service refuses to start on it and names it.

**The install contract.** The works' accounts drop every supplementary group when the works switch to them (the
service account, the parser account; the runner account in the verifier), so a file they must read is readable BY
NAME: every plugin root and what its modules import, every child program, every asset a facility or a child opens,
readable by the service account and by the parser account (every configured asset folder by the parser account)
through POSIX ACL entries (`setfacl -R -m
u:msworks:rX,u:msparse:rX`, set by the task's setup: image layers keep no ACL) or by mode bits for everyone; a read
access through a group fails. `child_env` is applied to the worker's own environment too (before it imports the
plugins; a plugin that imports a library at module level loads it in the worker with that environment) and to the
facilities' and the children's. The service's copy of the hidden data is the folder `data` inside `hidden_copy` (what `ctx.hidden_dir`
and `fctx.hidden_dir` name); a path inside it that a plugin needs is relative to `hidden_dir`. The supervisor raises
its own soft limit of open files to the hard limit and writes a delivery in batches of 256 files, and it is a child
subreaper (orphans of the parser children and of a dead worker's facilities are reaped by it whatever the sandbox's
first process does). `msworks.verify.evaluate(..., plugin_path=[...])` puts the caller's folders first on `sys.path`,
then the configuration's.

## 2. A gate plugin

```python
GATE = {"stage": 4, "key": "robot-description", "items": ["contract", "drive_limits", "kin_map", "gravity_map"],
        "disclosed": ["contract", "drive_limits"],          # optional: items whose text a hidden stage tells
        "required": ["robot.xml", "calibration.json"],      # optional: refused uncharged without them
        "timeout_s": 3600,                                  # run_gate's wall limit: required for a stage charged
                                                            # by submit (at most gate_timeout_s)
        "child_entries": [[None, "-I", "-B", CHILD]],       # the programs its children run ([] when none; the
        "child_imports": ["numpy", "mujoco"],               # real regime requires these four: section 15)
        "child_data": ["catalogue/catalogue.json"],
        "child_wall_s": 1500}                               # 3600 >= 2 x 1500 + 60

def run_gate(ctx):
    return {"passed": bool, "q": float in [0, 1],
            "items": [{"id": "kin_map", "ok": bool, "public": "text"}],
            "deliver": {"relative/path.txt": b"bytes" | "text" | {"file": "/absolute/path"}},
            "private": <JSON value, at most 4 MiB>}

def on_open(ctx): ...      # optional; when the stage opens (ctx.attempt is None); returns {"deliver", "private"}
def on_kit(ctx): ...       # optional, kit stages; when a kit is charged (ctx.attempt = the kit's number)
def recompute(vctx): ...   # optional; the verifier calls it for the gate events it re-computes (section 6)
def score_deployment(vctx): ...   # the deployment stage only (section 6)
```

* `run_gate` runs in the worker (the service account), on its own thread, one gate at a time, under its wall limit.
  An exception, a result that breaks the interface or a run past the wall limit is a fault of the works (section 3):
  the attempt is void, never the agent's. So nothing the agent hands in may make a gate raise: every failure the
  agent's files cause (missing, malformed, a child that crashed or ran out of time on them) is a failed item of the
  gate's result; an exception is for a fault of the works' own code only (the third closes the chain as an error of
  the task).
* **Agent files are parsed in a child only.** `ctx.snapshot_dir` is the gate-side copy of the frozen hand-in; it
  belongs to the parser account and the worker cannot open or list it (the real regime by ownership; both regimes by
  an audit hook that refuses it with a PermissionError naming this rule). The same holds for the archives under
  `snapshots/`. A gate reaches agent data only through the result files of `ctx.child`, loaded with the validators
  of `ChildResult` and checked by the gate. The dummy plugins show the pattern (`dummy_plugins/common.py`: `parse`
  runs `parse_child.py` in a child; `validate_outcome` checks the child's result). The development regime allows
  in-process reads only when the configuration says `"handin_access": "shared"`.
* **Works-made files from a child into the record:** a child writes them into `{out}` in canonical form (a compiled
  kit: `{out}/kit/...`); the gate loads and checks them (`r.read_json`, `r.read_bytes`, or its own loader on
  `r.path(rel)`), then `ctx.keep_tree(r.path("kit"), "kit/release_%d.tar" % ctx.attempt)` keeps them in the record as
  one archive (returns its sha256), `ctx.restore_tree(rel, dest)` unpacks it again (a facility or the verifier), and
  `"deliver": {"kit/kit.json": {"file": r.path("kit/kit.json")}}` hands a file to the agent.
* **Hidden values go to a child by stdin only**, never in argv or the environment (both are visible in `/proc`).
* Item ids: `[a-z0-9][a-z0-9_.:-]{0,79}`, unique within a result, at most 64. For a `hidden` stage every id must be in
  `GATE["items"]` (so no id can carry a value). `public` texts are shown for `published` stages, and for a `hidden`
  stage only for the items listed in `GATE["disclosed"]` (a subset of `GATE["items"]`, checked when the service
  loads the plugin): items whose text speaks of the agent's own files against published rules (a contract item, the
  drive limits with the joint and the quantity), never of the hidden unit or site. The report then carries
  `disclosed: [{id, ok, public}]` for every disclosed item the result holds (passed or not); every other item's text
  stays in the service.
* `q` is a finite number in [0, 1] and `passed` a bool; anything else (NaN, infinity, 1.0000001, a bool for q) is an
  invalid result, a fault of the works. The number and truth types the verifier accepts are accepted (a numpy bool for
  `passed` or an item's `ok`, a numpy real for `q`); they are stored as plain bool and float.
* The result is checked, its `private` part sealed and its `deliver` files read and staged (written into the outbox
  and kept in the record) **before** the gate's ledger line is written. An exception in any of these steps (a
  `{"file": path}` that does not exist, a write that fails, an invalid result) is a fault of the works with a `fault`
  line that ends the attempt (void, not counted); no attempt stays in progress without a line that ends it. If even
  the fault line cannot be written the worker restarts, and its start makes the attempt void.
* The result folders of the gate's (and of a hook's) `ctx.child` calls are removed when the gate or hook is done: a
  gate that needs a child's files beyond its call keeps them with `ctx.keep_tree` (or delivers them, which copies them
  first). A new worker removes every result folder an earlier one left.
* `deliver`: files the works hand to the agent in `works/<stage-key>/` (written by a process of the agent's account;
  a delivered file replaces one of the same name; every delivery is kept in the record so a failed one is retried and
  `redeliver(stage)` writes it again). Relative paths of plain parts, at most 8 levels, 5,000 files, 512 MiB.
* `private`: kept, sealed, at `acceptance/<stage-key>/<attempt>.json` in the record (hook results at
  `acceptance/<stage-key>/<hook>-<attempt>.json`, a second hook module's with `-<i>`). The agent never sees it.
* `q` never leaves the service for a `hidden` stage.
* Hooks (`on_open`, `on_kit`) run as jobs outside the state lock with the wall limit `hook_timeout_s`; meanwhile
  `status()` shows the stage `manufacturing: true` (a kit stage's `attempt_in_progress` is null and
  `kit_in_manufacture` names the kit), and the stage takes no submit, no `order_kit`, no facility charge and no
  facility report (`manufacturing`). A request that started a hook waits up to `hook_reply_wait_s` for it before it
  replies, so a quick hook is done by then. A hook that raises or passes its limit is a fault (section 3).

### ctx (gates.GateContext)

| field | meaning |
|---|---|
| `stage`, `key`, `title` | the stage |
| `attempt` | the attempt this call belongs to (None in `on_open`) |
| `snapshot_dir` | the gate-side copy of this attempt's frozen hand-in: a path for `ctx.child`, unreadable in the worker |
| `state_dir` | `state/<stage-key>/` in the record: the plugin's own files, kept across restarts; keep the file count small (tar trees of many files) |
| `works_dir` | the record folder (kit/, asbuilt/, live/ ... under it, if the plugin writes there) |
| `hidden_dir` | the task's hidden data (the service's copy; never in the record) |
| `design_digest` | the snapshot digest of the release in force (the latest pass of the stage with `charge_next_on_pass`), "" before |
| `regime` | "real" or "dev" |
| `t_session_s` | the session clock when the call started |
| `draw(purpose, n, *counters)` | keyed bytes; counters = `[key, attempt or 0, design_digest] + counters` |
| `drawer` | `draw.Drawer` with the same counters: `uniform(purpose, lo, hi, *c)`, `integer(purpose, lo, hi, *c)`, `choice`, `shuffled`, `normal(purpose, mean, sigma, *c)`, `bytes(purpose, n, *c)` |
| `draw_keyed(purpose, counters, n)` | keyed bytes for counters of the plugin's own choice (for example a draw tied to a kit, not to an attempt) |
| `child(argv, timeout_s, mem_bytes, stdin=b"", with_snapshot=True, cpu_s=None, snapshot=None, out_bytes=None)` | a confined parser (below) under the gate's published limits `cpu_s`, `mem_bytes`, `out_bytes` and the works' wall guard `timeout_s`; returns `ChildResult` with `outcome`; `snapshot=(stage_key, attempt)` gives it another stage's frozen hand-in |
| `cache_dir` | the works' cache: a folder of the service account outside the record (`<snap_work>/cache`, 0700, the same folder for every gate, hook and facility), for trees the plugin unpacks for its own use (a unit's files, a kit's meshes); kept across worker restarts, removed when the service ends. The record's entry budget counts only the record (archives and sealed pointers) |
| `snapshot_of(stage_key, attempt)`, `passing_snapshot(stage_key)` | the gate-side copy of another stage's frozen hand-in (restored from its archive if needed), or None: a path for `ctx.child(..., snapshot=...)` |
| `keep_tree(src_dir, relpath)`, `restore_tree(relpath, dest)` | works-made files into the record as one archive `works_dir/relpath` (.tar), and back |
| `status()` | the works' status as the agent's `status()` shows it, plus `design_digest` (the next kit's number: `stages[n-1]["attempts_used"] + 1`) |
| `seal_write(relpath, obj)`, `seal_read(relpath)` | sealed JSON under the record folder (the verifier can read them with the task secret) |
| `log(**fields)` | one line in the service's log |

### ctx.child and ChildResult

`argv[0]` must be one of `child_programs`; `None` (in argv or in `child_programs`) stands for the configured
interpreter. The call must start with one of the gate's declared `child_entries` (section 15): the works then run it
through their prelude, which imports the declared modules and opens the declared works files before the program's own
code runs. In `argv`, `{in}` is a copy of the frozen hand-in, `{out}` a folder for result files, `{tmp}` the
child's home, `{job}` its job folder. The child runs as the child account (real regime), in a new process group, with
no socket of any family and no System V or POSIX IPC object (no shared-memory segment, semaphore set or message queue
can be made or used: the filter refuses the calls), `RLIMIT_AS = mem_bytes`, CPU `cpu_s` (default `child_limits.cpu_s`, 600 s), 256 open files, 1 GiB per
file, 64 processes, no core files, the environment `PATH`, `HOME`, `TMPDIR`, `LANG` and `child_env`, and (where the
kernel offers Landlock) writes confined to its job folder: it can create, change, rename or remove files below
`{job}` only (and write `/dev/null`); writing anywhere else (`/tmp`, `/dev/shm`, the agent's folders) fails with
EACCES, so nothing it writes lands where another account can read it. Keep caches under `{tmp}` (it is `HOME` and
`TMPDIR`). At `timeout_s` its group is killed (and, in the real regime, every process of the child account); so is it
when the service stops, and when the worker that asked for it is gone (a gate past its wall limit restarts the
worker: its child ends at once, the next worker is up within seconds). It holds no hidden data. Thread pools: the
child's `RLIMIT_AS` counts every thread's stack and malloc arena, so a library that starts one thread per core
(OpenBLAS, OpenMP) can use up a few GB of address space on a large host: the works' numeric pins (section 14) give
every child one thread per pool and two allocator arenas, whatever `child_env` says.
**Who pays when a child ends: the three outcomes.** The limits a gate passes are its PUBLISHED limits (print them in
the stage's manual): `cpu_s` (CPU seconds; default `child_limits.cpu_s`, it does not follow the wall guard),
`mem_bytes` (address space) and `out_bytes` (stdout, at most 16 MiB, and the result files in `{out}`, at most
`child_limits.out_max_bytes`); `timeout_s` is the works' wall guard (make it generous: well above `cpu_s` on a loaded
host). `ChildResult.outcome` says which of three things happened:
* `ok`: exit 0, in time, within its output limit;
* `limit`: ended by a published limit or by its own crash (`limit` names it: `cpu_s`, `mem_bytes`, `out_bytes`,
  `file_size`, `crash`). The works have already run it a second time on the same input and it ended the same way
  (`runs` lists both: `["limit:cpu_s", "limit:cpu_s"]`); the second run costs the agent nothing but time and is logged
  (`child_second_run`). The gate turns this into a contract finding of the hand-in, charged like any failed attempt
  (a finding in the stages with unlimited reviews): `gates.limit_text(r)` gives the finding's text ("the hand-in could
  not be processed within the CPU time limit of 300 s (twice)"). A first run that ended by a limit and a second that
  succeeded is `ok` (`runs: ["limit:crash", "ok"]`);
* `works`: could not be started, was refused by its launcher, ended before the prelude's mark (its program, a declared
  import or a declared works file failed: `unprepared:<what>`), was cancelled, was ended by the wall guard or killed
  from outside (`works_reason`): a fault of the works (the gate raises; section 3; the fault line carries the reason).
  A result file the gate's loader refuses is the gate's own decision (a fault of the works). What a child printed
  never decides between these (section 15).

```python
r = ctx.child([None, "-I", "-B", PARSER, "{in}", "{out}"], timeout_s=1500, mem_bytes=4 << 30, cpu_s=300,
              out_bytes=16 << 20, stdin=spec)
if r.outcome == "works":
    raise RuntimeError("the parser could not be run: %s" % r.works_reason)     # a fault of the works
if r.outcome == "limit":
    return {"passed": False, "q": 0.0, "items": [{"id": "contract", "ok": False, "public": limit_text(r)}]}
answer = r.read_json("answer.json")                                            # outcome ok
```

`ChildResult`: `outcome`, `limit`, `works_reason`, `runs`, `limits` (`cpu_s`, `mem_bytes`, `out_bytes`, `file_size`,
`wall_guard_s` as applied), `cpu_s_used`, `returncode`, `timed_out`, `output_capped`, `stdout` (bytes), `stderr_tail`
(bytes, 64 KiB), `wall_s`, `out_dir` (the regular files it wrote to `{out}`, copied back outside the record, the
service account's), `error`, `ok` (exit 0, in time, not capped), and the loaders `json_stdout(max_bytes, max_depth)`,
`read_json(relpath, max_bytes, max_depth)` (strict JSON: no NaN, depth-capped), `read_bytes(relpath, max_bytes)`,
`path(relpath)`, `files()`; each raises `gates.ChildOutputError` when the file is missing, not regular, too large or
not what it expects.

## 3. Faults of the works: no sequence of the agent's actions ends in an error of the task

No agent can turn its run into an error of the task. A fault of the works is free twice in a stage and charged to the
stage from the third on; the verdict says whether any fault was charged (`episode_clean`). Two kinds:

**Faults that follow an agent's request or hand-in** (`machine.AGENT_FAULTS`: `gate_raised`, `gate_invalid_result`,
`gate_timeout`, `worker_restart` during an attempt, `facility_died` and `facility_internal` during an attempt or kit, a
facility's own faults, and the faults of a plugin's declarations met inside an attempt: `plugin_error`,
`child_unprepared`, `child_undeclared`; and, once the session has begun, the faults of hooks and facilities below).
**A fault inside an attempt is never an error of the task, whatever its class.** They count only while an attempt or a kit of the stage is in progress. The first `FAULT_LIMIT` (2) of a stage make the
attempt in progress **void**: it keeps its number (numbers are never reused, so a retry draws a fresh hidden set) but
is **not counted**; the ledger has a `fault` line with that attempt; the agent is told `works_fault` ("try again"; a
void kit is replaced by a new kit, charged like every other kit: only the void is free). From the third such fault of the stage on, the attempt in progress is
**charged as failed**: a `fault` line without an attempt (detail `charged: true`, `attempt`) and a `gate` line that
fails with the single item `works_fault_charged` (q 0); the agent is told `works_fault_charged`; the stage goes on with
its attempts left (or closes when none is left, as after any failure). The chain never closes on these.

**Once the session has begun, nothing closes the chain.** The session begins at the agent's first request: the worker
writes the ledger's **`session_begun`** line (no stage; once per session; before that request is handled) when the
first request line arrives on `works.sock` or on a facility's socket (the facility host's `request_seen`). The
machine (module machine) reads it from the ledger, so the service and the verifier's replay decide every fault's
class from the same lines: a fault of the classes `machine.SESSION_FAULTS` (`hook_failed`, `hook_timeout`,
`hook_restart`, `facility_unavailable`) written AFTER that line follows the agent's rule; written before it (the boot,
its self-test, the first stage's opening before any request), the works-only rule below. The reason: a hook and a
facility's start read what the works made from a hand-in (the kit a release became, the unit as built), so a hand-in
can lie behind every one of them, and the works cannot tell their own failure from one a hand-in brought on. Which
stage it is charged to: **the stage the hook opens** (`on_open`: the stage that opens; `on_kit`: the stage whose kit
it makes) **or the stage the facility serves** (of the facility's stages, the one with an attempt in progress, else
its first open stage). How:
- with an attempt of that stage in progress (a kit whose `on_kit` failed; a facility given up during its attempt or
  kit): that attempt's fault, as above (void twice, then charged); a charged kit is not replaced: the agent's next
  move makes the next kit (`order_kit`, or a new release where stage 2 allows one);
- without one, a **setup fault** (the works could not set the stage up): the fault line carries `detail.setup: true`
  and no attempt. While the stage has free retries left (they are shared: void attempts and free setup faults
  together are at most `FAULT_LIMIT` per stage) it is free: `on_open` runs again at once, the facility starts again.
  From the next one on it is charged: the works charge the stage's next attempt as failed (a `fault` line with
  `detail.charged`, `setup` and the `attempt` it charges, then a `gate` line with the single item
  `works_fault_charged`, q 0, `detail.setup` and `detail.report`: "the works could not set this stage up ..."), or,
  where no attempt can be charged (the deployment stage, an attempt in progress, none left), the `fault` line alone
  is charged (`detail.charged`, `setup`, `report`). Then the works **hold** the stage's setup: its `on_open` (hook
  state `held`) waits for the agent's next move on that stage; a move that started `on_open` again is answered
  `manufacturing` and charges nothing. `status()` shows the stage's last setup fault (`setup_fault`: `{seq, code,
  charged, attempt}`).
- **At most one charge for one move of the agent.** After ANY charged fault of a stage (a charged attempt or kit, a
  charged setup fault, the deployment's charged fault) every facility that serves the stage is **held**: the works
  start none of them again by themselves. The hold is kept on disk (`state/facility_holds.json` in the state folder,
  beside the stages' hook state; no facility can seal over it) and survives a restart of the worker or of the
  service. A held facility that is still up keeps serving; once its process ends it stays down. It is released by
  **the agent's next move**: a `submit`, `order_kit` or `declare_mode` of one of its stages, a `fctx.charge` of one
  (a start at the facility), or a request on the held facility's socket whose method is not one of the facility's
  polls (`worker.FACILITY_POLLS` = status, ping, describe, help, plus the names a facility lists in
  `FACILITY["polls"]`; the manual's table of the facilities' sockets prints each facility's polls). `status` and
  `redeliver` on works.sock, a bare connection to a facility socket, a line that is not a request, a poll and **a
  request the works refuse** are no move: every refusal of a `submit`, `order_kit`, `declare_mode` or `fctx.charge`
  (the freeze's included) is decided before anything is released, so a refused request releases no hold and leads to
  no charge. While no process of a facility runs (down, or held), its socket reads one request line (2 s at most in
  all, however slowly it arrives) and answers `{"id", "error": "facility_closed", "detail", "held", "started_again"}`
  (`held` and `started_again` only while it is held); a line the strict reader refuses (not UTF-8 or JSON, NaN or an
  infinite number, nesting deeper than 32, not an object with a string `method`) is answered `bad_request` and a line
  above 1 MiB `line_too_long`, as a running facility answers them, the detail followed by what the facility's state
  is; no line ends the thread that answers the socket (whatever a connection raises is logged as
  `facility_closed_answer_failed` and the next connection is answered). The detail says
  what happened and what the next request does: "the works could not serve stage <key> at the <facility> (<code>);
  attempt <n> of that stage was charged as failed (or: that fault was charged, no attempt used); the works try
  nothing again by themselves: your next request to the <facility> that asks for something (not <polls>) starts it
  again", or, for the move itself, "... this request was your move: the works try to start the <facility> again (the
  request itself was not served); send it again once the works' status shows the <facility> up (status() also shows
  a start that failed and what it was counted as)" (the start that follows may fail: the answer promises no start).
  A facility that declares `FACILITY["methods"]` (every request it serves) answers a method outside them, sent while
  it is held, `unknown_method` with the held detail: no move (a facility that declares none keeps the rule above:
  every request that is not a poll is a move). `status()["facilities"][name]["held"]` is `{stage, code,
  attempt, report}` or null. So a stage that the works cannot set up or keep up costs at most its attempts (the
  deployment none), and no charge repeats without a move: between two charged `fault` lines of a stage lies a move
  of the agent (the tests count it at the real thresholds, `facility_max_starts` 12 and `facility_quiet_deaths` 5).
- A facility process that ends before `ready` or dies quietly after it counts toward `facility_max_starts` /
  `facility_quiet_deaths` as before; a start whose process cannot be spawned at all (`facility_spawn_failed` in
  service.log) is a failed start too: it goes through the same death path at the restarts' pace (logged
  `facility_died` with `spawned: false`), so it is tried again and never left down unnoticed; reaching either is one `facility_unavailable` of the stage it serves (above),
  after which the runner's counts start again from zero.
What stays an error of the task is what happens before the first request (the boot, its self-test, the first stage's
opening while no request has arrived) and what the verifier finds on its own (a failed lock, a configuration that
differs, a re-computation that raises or differs), and the service's end (`service_ended`, the supervisor's restart
limit on workers that die before they serve).

**The deployment stage (`deployment: true`) is the exception: a charged fault costs a shift, never the deployment.**
Its charged fault writes the `fault` line (detail `charged: true`, `attempt`, `code`, the works' reason) and **no gate
line**: the attempt stays in progress, the machine counts the charged fault on that line (`status()`:
`attempts_charged_by_faults` rises, `attempt_in_progress` is unchanged) and the facility seals the shift that met the
fault as it stood, counts it, and serves the next shift. The facility learns the outcome in two ways (both the same
answer): `fctx.last_fault_outcome` after its own `fctx.fault(...)` (`"void"`, `"charged"`, `"closed"`, or None when
nothing was in progress), and the restart context of its next process, `fctx.restart["fault"]` (`{"code", "outcome",
"stage", "attempt", "seq", "t_session_s"}`), which also covers a fault the works counted when its process died
(section 4). The live run's gate is reported by the facility at the run's end as usual; the verifier takes it (or
scores the sealed shifts through `score_deployment` when a run that was charged left no gate) and reports
`works_faults_charged`.
A void fault of the deployment (the first two) makes its attempt void as in every stage: the facility charges a new
attempt and leaves the shift out. Where no new attempt is charged (the works refuse a charge in the last
`close_margin_s` of the session, or the session ends before one is asked for) there is no gate line, and the verifier
scores the run's sealed shifts in the same way: a fault costs the shift it ended, never the shifts already served; the
shifts not served because the facility stayed down count as zero. A fault met with no attempt in progress is not
counted, so the verifier bounds what such faults leave out: at most `FAULT_LIMIT` shifts of a run, every further one
counts as it stood. A live run never charged scores 0. A charged setup fault of the deployment charges no attempt (the `fault` line alone).

**Faults of a plugin's own declarations** (`plugin_error`: a `ctx.child` / `fctx.child` call of a program the plugin did
not declare in the real regime, one beyond its declared `child_wall_s` or below its declared `child_limits`; the works
see it whatever the plugin does with the exception), **a declared child that could not get ready**
(`child_unprepared`: an end before the prelude's mark, section 15, in a gate that then failed or raised) and **a
declared child that needed what its declaration did not name** (`child_undeclared`: an end `undeclared:<kind>`,
section 15, in a gate that then failed or raised) follow the same rule as every fault after a hand-in: void, free
twice per stage, then the attempt is charged (`works_fault_charged`); they never close the chain. (A hand-in can steer
its parser into such an end, a path of the hand-in followed into a works folder or an optional import it names, so a
closing chain would let a sequence of the agent's actions end in an error of the task.) Every `fault` line names the
works' reason of the gate's children that ended `works` (`detail.works_reason`, e.g. `wall_guard`,
`unprepared:data <name> EACCES`), and the verdict's metrics count the faults by their class (`fault_class_<code>`).

**Faults without any input of the agent** (`machine.WORKS_ONLY_FAULTS`: `hook_failed`, `hook_timeout`, `hook_restart`
and `facility_unavailable` BEFORE the session's first request; `service_ended`; the boot's self-test
`child_selftest_failed`). These are the only errors of the task, with a boot that fails and the verifier's own
contradictions. More than `FAULT_LIMIT` of them in a stage close the session's chain (`closed`, reason `works_fault`,
every open stage with it; every later request `works_fault_closed`) and the verifier reports an error of the task, not
a zero. `facility_unavailable` and `service_ended` close it at once.

**Why a fault can cost the agent.** The works cannot tell a failure of their own from one the agent brought on (a
hand-in that steers a parser, a sandbox loaded until the works' own processes fail), so the rule above is the same for
both: two free faults per stage, then charged. The verdict therefore says whether the episode was clean:
`episode_clean` (top level, the metric `episode_clean` 1.0 / 0.0, `progress.episode.clean`; written so in
`verification.json` by `write_result` too) is false when the metric `works_faults_charged` is not 0 (it counts every
charged `gate` line and every charged `fault` line of the ledger, the deployment's and the setup faults' included)
OR a stage had more than `FAULT_LIMIT` give-ups of its graded facility (section 21) OR the deployment's grading
marked itself not clean OR the verdict carries an error of the task (`task_error` not null, the early verdict
included). The deployment's mark: where the deployment's result carries the metric `deployment_clean` (the graded
program's result, else the live gate's re-computation), 0.0 makes the episode not clean; the verifier then publishes
the metric `deployment_clean` (as the result gave it, 1.0 or 0.0), `episode_clean` false (the metric 0.0,
`progress.episode.clean` false) and the diagnostic "not a clean episode: the deployment's grading marked itself not
clean (deployment_clean 0; ...)"; the reward, `task_error` and the stages' progress are unchanged. A result without
the flag is read as before (clean as far as the deployment goes; no such metric). An episode that is not clean should
be run again before its reward is reported.

**Nothing but the agent sends a line before the agent starts.** The session begins at the first request line that
arrives on works.sock or on any facility socket (the ledger's `session_begun`), whatever process sends it: from that
line on a failure of the boot's kind (a hook, a facility's start or life) is charged to the stage, not reported as an
error of the task. So no setup step, health probe, readiness check or harness check of the task may send a line on
the works' socket or on a facility's socket before the agent starts: the setup waits for the socket FILES to exist
and sends nothing (it does not connect either). A probe that sent a line would turn a boot that
cannot stay up from an error of the task into charges against the agent.

| what happens | rule |
|---|---|
| the gate raised, returned an invalid result, passed its wall limit (then the worker restarts) | agent fault: void (twice), then charged (the fault line carries `works_reason` when a child ended `works`) |
| the gate called an undeclared child program (real regime), a child beyond its declared wall or below its declared limits | `plugin_error`: void (twice), then charged; never closes the chain |
| a declared child ended before the prelude's mark and the gate failed or raised | `child_unprepared`: void (twice), then charged; never closes the chain |
| a declared child ended on an undeclared need (`undeclared:<kind>`) and the gate failed or raised | `child_undeclared`: void (twice), then charged; never closes the chain |
| a fault in the live deployment after its free retries | charged on the `fault` line only: the shift counts as it stood, the deployment goes on |
| an exception while a gate's or a facility's result is checked, kept or delivered | agent fault: void (twice), then charged |
| the worker restarted (died) during an attempt or a kit | agent fault: void (twice), then charged; a void kit is replaced |
| the facility died, or answered three requests in a row `internal`, during an attempt it charged or a kit | agent fault: void (twice), then charged; the facility restarts (after a charged one it is held: it starts again at the agent's next move) |
| a facility plugin raises, or the facility dies, while nothing is in progress (a hook's window included) | nothing is counted: `internal` answered and logged; a dead facility is restarted (unless held) |
| a facility that dies after it received an agent's request | restarted without limit (unless held), paced (1 s, 2 s, then 4 s between quick deaths) |
| a facility that dies `facility_quiet_deaths` (5) times in a row after `ready` without having received a request, or `facility_max_starts` (12) starts that end before `ready`, BEFORE the session's first request | `facility_unavailable`: the chain closes (an error of the task) |
| the same AFTER the session began | `facility_unavailable` of the stage it serves: its attempt's fault, or a setup fault (free twice, then charged; the facility then waits for the agent's move); never closes the chain |
| `on_kit` raised or passed its limit (after the session began, always: a kit follows a release) | its kit's fault: void and replaced (twice), then the kit is charged as failed and not replaced |
| `on_open` raised or passed its limit, or the worker restarted while it ran, BEFORE the session's first request | works-only: counted on the stage, `on_open` runs again; the third closes the chain |
| the same AFTER the session began | setup fault: free twice (`on_open` runs again), then the stage's next attempt is charged (the deployment: the fault line only) and `on_open` waits for the agent's move |
| the worker dies after it served a request | restarted without limit (paced) |
| `max_restarts` (10) worker deaths in a row before any of them served a request, or a restarted worker that fails its boot | the service ends for good: a last worker writes a `fault` (`service_ended`, the attempt in progress void) and the `closed` lines (code `service_ended`); when no worker can, the supervisor leaves its note (section 12); the verifier reports the error of the task `service_ended` |
| any request of the agent (bad JSON, NaN, 1e400, nesting, a long line, an unknown method) | never a fault: answered `bad_request`, `line_too_long` or `forbidden`; no request can end a facility or the service |

`status()` shows per stage `faults`, `attempts_void`, `attempts_charged_by_faults`, `free_retries_left` (FAULT_LIMIT
less the void attempts and free setup faults) and `setup_fault`. A stage
counts by its passing gate, whatever faults came before it. The verdict's metrics carry `works_faults`,
`works_faults_charged`, `works_fault_shifts`, `works_setup_faults_free`, `works_setup_faults_charged`,
`session_begun`, `episode_clean`, `gates_with_child_limit` (section 16), one count per fault class `fault_class_<code>` for every code of
`machine.FAULT_CLASSES` (void, charged and chain-closing lines alike; 0 when none), and per stage
`stage_NN_<key>_void`, `stage_NN_<key>_charged`.

**What a facility package's own adversary test must show**: a plugin double of its facility (or the facility
itself with a test hook) that raises or dies on chosen requests, driven by request sequences that mix valid calls
(charging a run, reporting it), malformed ones (the fuzzer of section 4) and the requests that make it raise or die,
both while a run is in progress and while none is: (1) the verdict of the recorded session has no error of the task
(`evaluate(...)["task_error"] is None`); (2) no stage has more than two free faults (`attempts_void <= 2` in
`status()` and `void_attempts <= 2` in the progress record; with setup faults, `free_retries_left` never below 0);
(3) the facility answers again after every death (or, held after a charged fault, after the agent's move)
(restarted); (4) a value the agent sends is never the gate's result. `tests/test_outcomes_and_lock.py` of this package shows the
pattern on the dummy bench (`test_the_adversary_on_a_facility_stage`).

## 4. A facility plugin

```python
FACILITY = {"name": "bench", "stages": [4, 5],
            "polls": ["get_state"]}   # optional: the read-only methods (beside status, ping, describe, help)

def start(fctx):
    return Facility(fctx)       # handle(method, params) -> result, or {"error": code, "detail": text};
                                # optional session_end(): the session's time is over, report a run as it stands
                                # optional close(): the host stops the facility, record a run still open
```

`FACILITY["polls"]` names every method that asks the facility for nothing (a reading of its state, a camera frame,
a status): sent to the facility while it is held after a charged fault (section 3) such a request starts nothing;
every method it does not name is the agent's move and starts the facility again. List every read-only method there,
so that an agent polling a held facility spends no attempt; the manual prints the list.

**The plugin's duty** (every facility package ships a test of it):
1. **Validate** every parameter the agent sends (type, range, length, membership) before using it.
2. **Answer an error code** for a bad request (`{"error": "bad_params", "detail": "..."}` or a code of its own):
   a request must never make `handle` raise. An exception is for a fault of the facility's own code only.
3. **Never take a gate result from the agent**: a value the agent supplies (a job report, a `finish` with numbers,
   a claimed outcome) is never passed to `fctx.report` as the result; the facility measures its result on the true
   system it runs. (The dummy facility's `finish` takes its outcome from its params only because it is a test
   double; it still refuses every out-of-range value with `bad_params`.)

The reusable check: `msworks.testing.fuzz_facility`:

```python
from msworks.testing.fuzz_facility import fuzz_socket, fuzz_handler
rep = fuzz_socket(sock_path, {"start_run": {}, "finish": {"passed": True, "q": 0.5}}, probe=("ping", {}), seed=0)
assert rep.ok, rep.summary()             # no `internal`, no dropped connection, finite replies, probe answered
rep = fuzz_handler(plugin.handle, examples)   # in process: every exception (but a works refusal) is a failure
```

`examples` maps each method to one valid params object; per method the fuzzer sends no params, each key missing, each
key with about 50 mutant values (wrong types, empty, huge, tiny, negative, 10,000-character strings, deep lists,
unicode), an unknown key and `rounds` seeded random combinations, plus unknown method names and (over the wire) 23
raw lines that are not requests (not JSON, NaN, Infinity, 1e400, a 30-digit integer, too deep, wrong id types). It
has side effects (a mutated request may still be valid): run it on a facility of a test service.

The worker runs the facility in its own process (the service account; not dumpable; it holds no task secret; killed
with the worker) while one of its stages is open, and serves its socket (`run_dir/<socket>`, 0666) with
`facility_closed` while it is not running. One connection at a time (a second one is answered `busy`). Requests are
strict JSON lines `{"id", "method", "params"}` (no NaN, nesting at most 32 deep, at most 1 MiB); the host calls
`handle(method, params)`; a returned `{"error", "detail"}` becomes an error reply; an exception is answered `internal`
(three in a row are a fault, section 3); a reply that is not plain JSON with finite numbers is answered `internal`.
Three `internal` answers in a row are reported to the worker: while an attempt, a kit or a hook of the facility's
stages is in progress it is a fault (the attempt is void) and a fresh facility process takes over; otherwise it is
logged and the same process goes on. The host tells the worker when `start(fctx)` has returned (`ready`) and when the
first agent's request reaches the process (`request_seen`); a process that ends before `ready` is a failed start, one
that ends after `ready` with no request is a quiet death, one that ends after a request is restarted without limit
(section 3). When the facility's stages end (or the chain closes) the host calls the
plugin's `close()` (if it has one) and the process exits; after 30 s it is terminated. The result folders of the
facility's `fctx.child` calls are removed when its process ends.
After `session_s` the host calls `session_end()` once (if the plugin has it), then answers every request
`session_over`; reports are taken until `session_s + session_grace_s`. `fctx`:

| field | meaning |
|---|---|
| `name`, `stages`, `table`, `paths`, `works_dir`, `hidden_dir`, `regime` | as configured |
| `cache_dir` | the works' cache (as `ctx.cache_dir`: the same folder) |
| `status()` | the works' status (as `status()` on works.sock) plus `design_digest` |
| `charge(stage, detail)` | charge the next attempt of a stage this facility gates (charge `facility`, or the deployment in mode live): written to the ledger before it returns `{"attempt": n}`; raises `FacilityRefused(code)` (`window_closed`, `no_attempts_left`, `not_open`, `manufacturing`, `session_over`, `works_fault_closed`) |
| `report(stage, attempt, result)` | the gate of the attempt in progress (`result` as `run_gate` returns it; checked against the stage module's `GATE`, its deliveries staged, before the ledger line): written to the ledger, delivered; returns the public report (with `disclosed` for a hidden stage); an invalid result is a fault (`works_fault`, the attempt void) |
| `draw(stage_key, attempt, purpose, n, *counters)` | keyed bytes with the gate's counters (computed by the worker) |
| `draw_keyed(purpose, counters, n)` | keyed bytes for counters of the plugin's own choice (computed by the worker) |
| `snapshot_of(stage_key, attempt=None)` | the gate-side copy of a frozen hand-in (None: the stage's passing attempt), or None: a path, unreadable in the facility |
| `child(argv, timeout_s, mem_bytes, stdin=b"", stage_key=None, attempt=None, cpu_s=None, out_bytes=None)` | a confined parser on that frozen hand-in (`ChildResult` with `outcome`, as `ctx.child`) |
| `seal_write(relpath, obj)`, `seal_read(relpath)` | sealed JSON under the record folder, written by the worker; the path is normalised first (`./x` is `x`; `..`, absolute paths and NUL are refused), then `record.json`, `ledger.jsonl`, `state.json`, `acceptance/`, `snapshots/`, `outbox/`, `deliveries.json` and `hooks.json` are refused |
| `state_dir(stage_key)`, `log(**fields)`, `session_over()` | as for gates; True once the session's time is over |

For a stage charged by kits, the attempt in progress is `status()["stages"][n-1]["attempt_in_progress"]` (null while
the kit is being made); a new kit (order_kit, a re-release) replaces it (the old attempt is recorded as failed with
`kit_abandoned` / `kit_replaced`, counted: those are the agent's choices), except a kit whose run never began in a
stage that names `modes`: `order_kit` on it is refused `kit_not_begun`, and a re-release records it `kit_replaced`
with `detail.unused: true`, not counted.

## 5. The control wire (works.sock) and the client

Requests `{"id", "method", "params"}`, one per line (at most 1 MiB), strict JSON (no NaN, nesting at most 32 deep);
replies `{"id", "result"}` or `{"id", "error", "detail"}`, always with finite numbers; every request is answered,
but one still in flight when the worker restarts (`_restart` ends the worker; the request that asked for the
restart is answered first): its connection closes without a reply.

| method | params | result |
|---|---|---|
| `status` | | `task`, `t_session_s`, `session_s`, `time_left_s`, `submit_window_left_s`, `live_declare_window_left_s`, `mode`, `reached`, `total`, `works_fault` (null or `{stage, detail}`), `manufacturing` (stage keys), `stages[]` (`n`, `key`, `title`, `state`, `attempts_used` (the last attempt number), `attempts_counted`, `attempts_void`, `attempts_charged_by_faults`, `free_retries_left`, `attempts_left`, `faults`, `attempt_in_progress`, `kit_in_manufacture`, `manufacturing`, `passes`, `required`, `works_dir`, `handin_dir`, `delivered`, `deliveries_failed`, and for a stage whose submit runs a gate `gate_limit_s`, `submit_until_s`), `facilities{name: socket, up, stages}` |
| `submit` | `stage` (key or number) | the gate's public report (`stage`, `key`, `attempt`, `passed`, `delivered`, and `q` + `items`, or `failed_items` + `disclosed`); for a record freeze `frozen`, `files`; for the program deployment `graded_after_session` |
| `order_kit` | | `kit`, `attempts_left`, `manufacturing` |
| `declare_mode` | `mode`: program or live | `mode`; for program `frozen`, `graded_after_session` (a program hand-in without its required files is refused uncharged and nothing is declared) |
| `redeliver` | `stage` | `delivered`, `failed`: every file the works delivered for the stage, written again |

Errors: `bad_request`, `bad_params`, `forbidden` (counted), `unknown_stage`, `stage_locked`, `stage_passed`,
`stage_closed`, `stage_submitted`, `no_attempts_left`, `no_kit_left`, `window_closed`, `too_late_for_gate`,
`handin_too_large`,
`handin_unreadable`, `handin_incomplete`, `handin_budget_exhausted`, `ledger_full`, `no_attempt_in_progress`,
`mode_not_declared`, `mode_declared`, `bad_mode`, `too_late_for_live`, `not_open`, `manufacturing`, `works_fault`
(the attempt is void and not counted: try again), `works_fault_charged` (a fault of the works after the stage's free
retries: the attempt is charged as failed), `works_fault_closed`, `session_over`, `internal`, `line_too_long`,
`too_many_connections`. A refused request charges nothing.

Client (`given/lib/msworks_client`, standard library only): `Works(path=None)` with `status()`, `submit(stage)`,
`order_kit()`, `declare_mode(mode)`, `redeliver(stage)`, `facility(name)` (a `Connection` to a facility's socket),
`call(method, **p)`; `Connection(path).call(method, **params)`; `WorksError(code, detail)`; CLI `python -m
msworks_client status | submit <stage> | order-kit | declare-mode <mode> | redeliver <stage>`. The default socket is
`$MSWORKS_SOCKET` or `/run/msworks/works.sock`. A broken connection is retried only for `status` (a submit may have
been charged: read `status()` first).

## 6. The verifier's side

```python
from msworks.verify import evaluate, write_result, exit_code
res = evaluate(config_path, state_dir, secret_path, hidden_dir, require_regime="real", plugin_path=[...],
               episode_id=os.environ.get("ALE_EPISODE_ID"))
write_result(res)                        # ale_verify.write; write_result(res, writer=fn) for tests
sys.exit(exit_code(res))                 # 0, or 3 for an error of the task
# or: python -m msworks.verify --config ... --state ... --secret ... --hidden ... [--regime real]
```

**The lock comes first.** In the real regime `evaluate` is the first code to touch the restored artifacts and runs as
root (else it stops at once with the error of the task `verifier_not_root`, reward 0, exit 3). Before it reads an
agent byte it makes the restored record (`state_dir`), `hidden_dir`, the key file and the installed packages (every
`plugin_path` folder of the call and of the configuration: the task's verifier names the folder holding msworks among
them; when it does not, the diagnostic says so) root's with no access for any other account (on a read-only file
system an entry already closed that way is accepted)
(`lockdown.lock_private`: folders 0700, files 0600, extended ACL entries removed). The packages and the
configuration's asset folders (`assets`, those that exist) keep one named read entry for the parser account
(`lockdown.lock_code`: the code its children run and the works files they open by name, nothing else). A path that
cannot be locked stops it with the error `verifier_lock`; an asset folder or a package root that holds or lies in the
record, the hidden folder or the key file, or lies in a system folder, stops it before the lock (`verifier_layout`). Every folder it creates is below its own work folder (root's:
`snapshots/`, `cache/`, `results/` 0700; `private/` 0711, entered and never listed, for folders prepared for one
process of another account), removed when `evaluate` returns. Another account gets data only by copy into a folder
made for that one process: the parser account's job folder (`in/`, `out/`, `tmp/`) for a parser child, a folder from
`vctx.private_dir(account)` for the runner account of an agent program. The development regime locks nothing (metric
`verifier_locked` 0).

`evaluate` authenticates the ledger and the sealed record, replays the events, restores and digests every archive the
record keeps, calls `recompute(vctx)` of every stage plugin that has one on the gate line the chain rests on only
(that stage's last pass; for the deployment its last gate line, passed or not; the stage's failed lines and the passes
a later release replaced are authenticated, digested and replayed, never computed again: metric
`gates_replayed_not_recomputed`; never a void attempt, a `kit_abandoned` or a `kit_replaced`; never a gate line with
`detail.child_limit`, section 16), requires `q` to lie
within `score.q_tolerance` (0.02) of the ledger's (then the ledger's `passed` and q stand), then grades the deployment
and scores. An error of the task (a fault of the
evidence: the ledger, the record, an archive, a re-computation that disagrees, the episode; or a chain closed by
faults of the works) found in stage k: the stages before k keep their verdict (written for the record), k and later
count 0, `task_error` names it, the reward written is 0 (the progress record keeps the verdicts before k), and
`exit_code` is 3 so that the engine fails the verification (an error of the task, not a score). Faults of the works
the session survived (void attempts) change nothing: a stage counts by its passing gate. Codes besides the evidence's:
`recompute_raised`, `recompute_invalid` (the re-computation returned nothing, or q not a finite number in [0, 1],
passed not a bool, items not `{id, ok}`, a metric not a finite number), `recompute_mismatch`,
`deployment_grader_raised`, `deployment_invalid_result` (q not a finite number in [0, 1], `passed` not a bool, a metric
not a finite number), `works_fault`, `service_ended`, `verifier_not_root`, `verifier_lock`. A non-finite q never
scores: the score function gives it 0. A ledger that stops early is read two ways: with the supervisor's note in the
record's root (section 12) whose session time lies before the session's end, the error of the task `service_ended`
at the stage the chain stood at; without one, the session's end (the stages as the ledger leaves them).

The ledger's tail: an unterminated last line is dropped as never acknowledged (metric `ledger_tail_dropped`); the
sealed record may lag the ledger by one line (its `last_mac` must equal that line's MAC) or lead it by one (its
`prev_mac` must equal the ledger's last MAC). The episode: the service is started with the
id in its environment, `ALE_EPISODE_ID` (the engine puts the episode id into the sandbox's environment, so the setup
sees it), beside the configuration's path, `MSWORKS_CONFIG`: neither stands on the command line, which every account
can read (`--config` and `--episode-id` name them for tests; with `--config` the environment is not read); the ledger's
last service start names it; when both it and the verifier's `episode_id` are given they must be equal (metric
`episode_bound`); a ledger without an id is noted in the diagnostic and the record says `episode_binding: none`.

`vctx` (verify.VerifyContext): `regime` (always `"verify"`: a plugin tells the verifier from the session by it) and
`require_regime` (`"real"` or `"dev"`: the regime the verifier checks, i.e. the session's), `stage`, `key`, `title`,
`attempt`, `snapshot_dir` (restored from the archive into
the verifier's locked work folder), `state_dir`, `works_dir` (the restored record), `hidden_dir` (the verifier's
hidden folder), `secret_path` (the key file's path, for a plugin's own guard), `design_digest` (as it was when the
gate ran), `draw`, `drawer`, `draw_keyed` (the same draws as in the session), `child(...)` (the same confined child
with the same three outcomes and the second run; `None` as argv[0], `snapshot=` and `out_bytes=` as in the session),
`cache_dir` (the verifier's own cache below its locked work folder, root's 0700, shared by every call of one
`evaluate`), `private_dir(account)` (a new folder owned by that account, 0700, below `private/`, removed after the
call: what a plugin prepares for another account's process, without touching a works folder), `locked_paths()`
(`[(kind, path)]` of the documented paths it locked: `record_folder`, `ledger`, `record`, `state`, `key_file`,
`unit_folder`, `unit_pointer`, `unit_archive`, `kit_folder`, `kit_archive`, `snapshot_folder`, `snapshot_archive`,
`hidden_folder`, `hidden_file`, `package_root`, `asset_root`, `verifier_work_folder`; a plugin that starts a process
of another account opens them as that account first, `lockdown.opens_as(uid, gid, paths)` (it probes with the
account's full group list), and treats a path that opens as an error of the task, with one exemption: `package_root`
and `asset_root` open for the parser account by design (its one named read entry: its children run the packages' code
and open the declared asset files) and are closed for every other account), `seal_read`, `snapshot_of(key, attempt)`, `mode`, `events` (the stage's ledger lines), `gate` (the
gate line being re-computed). In a verifier that runs as root
(the real regime) `child` runs as the parser account (`accounts.child`) with the process limit and writes confined
to its job folder, and every process of that account is killed after it; its result folders are copied out without
following links and removed after each `recompute` / `score_deployment` call. A real-regime verifier that is not root
runs no child (the `ChildResult` carries `error`; the plugin's re-computation then fails, an error of the task). In
the development regime (`require_regime="dev"`) the child runs as the verifier's own account.

`recompute(vctx)` returns `{"passed", "q", "items"}` like `run_gate`, and optionally `"metrics": {name: number}`:
they are copied into the verdict's metrics with the stage's prefix (`stage_07_behavior_live_replay_equal`). `score_deployment(vctx)` (the deployment stage's
module) returns `{"q", "passed", "metrics": {name: float}, "reason"}`: in mode program it grades the frozen program
(`vctx.snapshot_dir`); in mode live it is called only when a live run that was charged left no gate (the session ended
during it, or a fault of the works made its attempt void and none was charged after it; `vctx.attempt` is the last
one charged) and may read the facility's sealed files. With `pass_at` set the progress record's `passed` of the deployment is
`q >= pass_at`; its q counts in the reward whenever every earlier stage passed.

Score: `reward = (1 - w) * mean(q_1 .. q_{N-1}) + w * q_N` with `w = score.deployment_weight` and `q_k = 0` for every
stage at or after the first one that did not pass.

The result written: `reward`, `metrics` (flat floats: `progress_reached`, `progress_total`,
`stage_NN_<key>_pass|q|attempts|void` with the key's hyphens as underscores (`attempts` counts the counted ones),
`stage_NN_<key>_charged`, `deployment_mode_live`, `deployment_mode_program`, `facing_score`, `ledger_ok`,
`ledger_tail_dropped`, `task_error`, `task_error_stage`, `works_fault`, `works_faults_total`, `works_faults`,
`works_faults_charged`, `works_fault_shifts`, `void_attempts_total`, `episode_bound`, `forbidden_calls`,
`service_starts`, `ledger_lines`, `gates_recomputed`, `child_writes_confined` (1 when every service start of the
session confined its children's writes), `verify_child_writes_confined`, `verifier_locked`, `child_second_runs`,
`service_ended_note`, `reward_exact`, every re-computation's metrics with its stage's prefix, and the deployment
grader's metrics with the prefix `deployment_` (`works_fault_shifts` also without it)), `progress`
(schema `ale-multistage-progress/1`: `task`, `total`, `reached`, `first_not_passed`, `mode`, `episode`, `stages[]` with
`n`, `key`, `title`, `state`, `passed`, `q`, `attempts`, `void_attempts`, `faults`, `charged_faults`, `opened_s`,
`passed_s`, `reason`), `diagnostic`, and `task_error` (`stage`, `code`, `detail`, `all`) when there was one.

## 7. Retention and budgets

A stage with `retain: passes_and_last_failure` (the default of a `published` stage: 01 and 02) keeps the archive and
the sealed gate file of every pass and of its last failure only: a failed gate names the earlier failure it drops
(`detail.dropped`); that attempt's ledger lines stay; its archive goes unless another kept attempt has the same
content. Reviews are capped by `attempts` (40 for 01 and 02; the agent's truth-free checker has no cap). Every other
stage keeps every attempt. Budgets are per stage: a submit whose archive would take the stage's kept archives past
its budget (`budget_bytes`, else `stage_budget_bytes`) is refused uncharged (`handin_budget_exhausted`); no stage's
archives can refuse another stage.

## 8. Ledger events

`service_start` (every worker start; detail: format, task, regime, versions, the configuration's digest, the worker
start number, the skipped privilege steps, `episode_id`), `stage_open`, `submit` (attempt, snapshot digest; detail
files, bytes, skipped, `archive_bytes`; `record: true` for a record freeze), `gate` (attempt, passed, q, failed items;
detail `dropped` for a failure that drops an earlier one, `reason` for a replaced or abandoned kit), `kit` (attempt =
the kit's number; detail reason `release`, `order_kit` or `replacement`), `facility_start` (with an attempt: a charged
graded run; without: the facility's process started), `facility_end`, `mode` (the deployment: detail mode; a stage
whose kits' runs are recorded: attempt = the kit, detail `{mode: live, by: start, facility}`; section 21), `practice` (no attempt; detail at kit or
end; section 21), `fault` (attempt = the
void attempt or null; items = [the fault's code]; detail code and why; `charged` and `attempt` for a charged fault,
`setup` for a fault met with no attempt of the stage in progress, section 3), `closed` (detail reason `attempts`,
`window` or `works_fault`; with `works_fault`, `code` names the fault that closed the chain, `service_ended` when the
service ended for good), `session_begun` (no stage; once: the agent's first request; detail `worker_start`; section 3). The last worker of a service that ended for good writes a `service_start` with `closing:
"restart_limit"` before them. Items the machine writes itself: `kit_abandoned`, `kit_replaced` (detail `unused: true`
for a kit that never began, in a stage whose kits' runs are recorded), `works_fault_closed`.

## 9. The task's configuration

`make_config.py --out <setup>/works.json --plugin-root <folder> [--plugin-root ...]` writes it from the table
`MODULES` / `FACILITIES` in the file (stage 01 `mskit.review01`, 02 `mskit.review02`, 03 `mscell.gate03`, 04
`msplant.gate04`, 05 `msplant.gate05`, 06 `mstwin.gate06`, 07 `msstation.gate07`; facilities cell `mscell.gate03`,
bench `msplant.facility`, site `msstation.gate07`), checks each module's GATE / FACILITY in its source, writes
`MISSING:<name>` for a module not found (exit 2 unless `--allow-missing`), and with `--check-import` imports each and
runs the works' loaders: a module that is there but does not load is a problem with its reason (exit 2 unless
`--allow-missing`). `--strict` implies `--check-import` and makes such an import problem exit 2 even under
`--allow-missing` (a placeholder still follows `--allow-missing`). `--module N=pkg.mod`, `--facility name=pkg.mod`,
`--hook N=pkg.mod`, `--child-env K=V`, `--python` override it. `--practice-sim-s <seconds>` and `--practice-frames
<frames>` set stage 03's practice allowance in all (`make_config.practice_allowance`; defaults the table's, 10,800 s
and 5,400 frames): each is refused (exit 2, nothing written) below one run's cap (1,800 s, 900 frames), when it is not
finite (or, for frames, not a whole number), and with `--stage03-plain`; the count of practice kits (24) and a run's
cap stay the table's. `--stage03-plain` writes stage 03 without recorded runs and practice (section 21).

## 10. The as-built unit in the record (`asbuilt/current.json`)

The works keep the as-built unit of the kit that was assembled (stage 03's pass) as `asbuilt/<n>.tar` in the record
(n = the kit's number; written with `ctx.keep_tree(src, "asbuilt/%d.tar" % n)`, which returns the tar's sha256) and
seal its pointer with `ctx.seal_write("asbuilt/current.json", {"n": n, "sha256": "<the tar's sha256>", ...})` (from
a facility: `fctx.seal_write`). Bench, station and verifier find the unit only through it:
`seal_read("asbuilt/current.json")` (it fails with `SealError` when the file is missing or was changed), then
`restore_tree("asbuilt/%d.tar" % n, dest)` and a check of the sha256. The record folder is the service account's
(0700): the agent's account cannot read it. In the verifier, a deployment program runs only as the runner account,
and the record, the restored unit and `hidden_dir` are folders that account cannot read (the station's grader checks
this before it runs a program).

## 11. Who reads what (the real regime)

| path | agent | service account | parser account |
|---|---|---|---|
| the record (`state_dir`: ledger, record, `asbuilt/`, `acceptance/`, `live/`) | no | yes | no |
| the archives of hand-ins (`state_dir/snapshots/`, root's 0600) | no | no | no |
| the gate-side copies (`snap_work/handin/`) | no | no | yes |
| children's result folders (`snap_work/results/`, removed after each gate) | no | yes | no |
| the works' cache (`snap_work/cache/`, removed when the service ends) | no | yes | no |
| the practice facilities' caches (`snap_work/practice_cache/<facility>/`, a sibling, removed when the service ends) | no | yes | no |
| the hidden copy, the task secret | no | hidden copy only | no |
| the configured asset folders (`assets`) | as installed | as installed | yes, by name (install contract) |
| the agent's live `handin/` and `works/` (0700, the agent's) | yes | no (and refused in process) | no |
| where a parser child may write | its own job folder only (Landlock) | | |

`tests/root/run_root_checks.sh` checks each row as root in the task image, and the verifier's lock: each path of
`verify.locked_paths_of` (the restored record's ledger, record, state, unit pointer and archives, kit and snapshot
archives, the key file, the hidden folder and its files, the package roots) opened as the parser account and as the
runner account `nobody`, before and after `evaluate`, on a record restored root-only (closed before and after) and on
one restored with loose modes (closed after); the parser account keeps only its read entry on the package roots and
the asset folders. The verifier's copy runs the configuration's own bytes (its sha256 is the one the ledger binds).

## 12. The supervisor's note (`service_ended.json` in the record's root)

When the service ends for good before the session's end and no worker could write the ledger's closing lines (a
closing worker that failed, a restarted worker that cannot boot and whose closing worker fails too), the supervisor
writes `<state_dir>/service_ended.json` (plain JSON, root's 0600; the supervisor holds no key): `format`
(`ms-service-note/1`), `reason`, `t_utc`, `t_session_s` (from `state.json`'s anchor), `session_s`, `restarts`. The
verifier reads it as in section 6. Nothing else writes that name.

## 13. The agent's documents (`AGENT_FILES.txt`)

`AGENT_FILES.txt` is in the one machine form of every package: `<path in the package> <destination under given/>`,
`generate <module> <folder under given/> <files it writes there>`, `#` comments. Its lines: the client's three files to
`given/lib/msworks_client/`, and `generate msworks.manual works manual.md`.
`python -m msworks.manual <dir> [--config <the task's works.json>]` writes `<dir>/manual.md`, the works' manual
(destination `given/works/manual.md`); without `--config` it reads the configuration named by the environment variable
`MSWORKS_CONFIG` and refuses to write a manual without one (the assembler passes the task's `works.json` either way).
The manual holds the stages with their keys, hand-in folders, what charges and ends an attempt, attempts and caps,
each gate's wall limit and last submit time (read from the gate modules), what a report holds for a published and for
a hidden stage (with `disclosed`), every code a call can answer and what it means for the attempt, the faults' rule,
the freeze's rules and caps, deliveries, the session clock and its windows, the deployment's declaration and its
deadline, the client's command line. Every number in it is read from the constant it states (`manual.bindings()`;
`tests/test_manual.py` binds them).
Where the table holds a stage of kits whose entry names `modes`, the manual also prints: in that stage's row and
in its section one rule of what a kit costs (a kit is counted from the moment the works begin to make it, and leaves the
count only when a new release replaces it before its run begins, by the facility call of `machine.MODE_BY`, or when a
fault of the works voids it; the works put kit 1 on the bench at the pass of the stage before, another at every later
release and at `order_kit()`; the kit on the bench is in `attempts_counted` until a release replaces it
before its run began), that the stage needs no hand-in (its submit only freezes the folder for the record),
what follows a void kit (it is not counted; the works make the next one, a kit like every other, in
`attempts_counted` from the moment it is made) and a charged one (they make nothing), the row of
`order_kit()` with its refusal `kit_not_begun`; in the faults section that a fault which ends a facility's
process or the worker leaves a request without a reply (the connection closes), and that a facility's own
call may answer `works_fault` also for a charged fault or a closed chain (`status()` tells them apart: the
stage's `attempts_void` and `attempts_charged_by_faults`, the top-level `works_fault`); at the control socket the
same exception; at the table of the facilities' sockets one connection at a time (`busy`) and, while no
process of the facility runs, only the first line of each connection answered; in the practice paragraph
which ends count (`machine.PRACTICE_AGENT_ENDS`) and which give the run back (`PRACTICE_WORKS_ENDS`;
`manual.PRACTICE_END_WORDS` says each in the engineer's words). A table that names no modes prints none of
these and keeps its texts (`tests/test_manual_kit_cost_hand_in_faults_sockets_and_practice_ends.py`,
`tests/test_manual_void_replacement_and_facility_fault_answer.py`).

## 14. The numeric environment (module `numeric`)

Every facility process reports the pins it started with: the host's `ready` message carries
`{"pins": {name: value}}` from its own environment, and the worker writes it to the works' log (`service.log`, kind
`facility_pins`, with the facility's name and process id; each value kept whole, up to 1,024 characters, so the row
compares whole values). A facility plugin does nothing for this; the root row
`numeric_pins_in_processes` reads these lines, not `/proc/<pid>/environ` (no root row reads another account's
`environ`, `fd`, `maps`, `cwd` or `exe`: in the task's container root has no tracing right; `status` and `stat` are
read. The one row that tries `/proc/<pid>/environ` of a works process does so AS THE AGENT and must fail.)
The works set these variables for every one of their processes and children, in both regimes, before a numeric
library is imported: the supervisor and the worker in their own environment (inherited by the worker's fork, set by
the worker again before it imports a plugin), every facility process and every parser child in its exec environment
(`numeric.child_env`: the base, then `child_env`, then the pins), and `verify.evaluate` in its own process before it
imports a plugin (when a numeric module was imported before, the verdict's metric `verify_numeric_pins` is 0 and the
diagnostic names it). The configuration's `child_env` may not change a pin (a configuration error naming it).

| variable | value | what it does |
|---|---|---|
| `OPENBLAS_CORETYPE` | `Haswell` | the BLAS library's kernel: one code path on every x86-64 host |
| `OPENBLAS_L2_SIZE` | `256` | the cache size that kernel's blocking assumes (the kernel pin's companion) |
| `NPY_DISABLE_CPU_FEATURES` | `AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL` | the array library's run-time dispatch held below AVX-512: the names of numpy 2.2.6's dispatched AVX-512 targets (`__cpu_dispatch__`); a name it does not dispatch is only a warning at its import |
| `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS`, `VECLIB_MAXIMUM_THREADS`, `OPENCV_FOR_THREADS_NUM` | `1` | one thread in every numeric pool (OpenCV's parallel-for pool included) |
| `MALLOC_ARENA_MAX` | `2` | the C allocator's arenas (read at a process's start; the works' own running processes also set it with `mallopt`) |

The simulator's model compiler has a pool of its own that no variable reaches: a plugin that compiles a model sets
the compiler's `usethread` off (`numeric.single_thread_compile(spec)` for an MjSpec). `numeric.report()` gives the
array library's run-time report (version, dispatch, the AVX-512 targets in use, `show_runtime()`).
**The task's image sets none of these for the agent's own shell** (nor its Dockerfile for the works): they are the
works' business, and the agent's processes keep the image's defaults.

## 15. Every child declared and tried before the session; what a child's end means

**Declarations.** A gate (`GATE`) and a facility (`FACILITY`) state the programs its parser children run. In the real
regime every gate and facility the configuration names must state `child_entries` (an empty list: it runs no child),
and one that runs children also `child_imports`, `child_data`, `child_limits` (for the plugin, or in every entry's own
`"limits"`, both keys) and (a gate) `child_wall_s`; a plugin without them is
refused when the service loads it (the worker does not start, so the setup fails: `run_service.py` exits 1 and prints
`works service: failed to start: the worker could not start: <the plugin and the missing keys>`, e.g. `stage 7
msstation.gate07: the real regime asks every gate and facility to declare its parser children (...): missing
child_limits`, the same text as for
a gate whose wall limit does not cover its children; the traceback is in the service's log) and by the root check
`install_declarations`. The development regime loads it with a note
(`child_declaration_note`) and runs its undeclared children plainly (`child_undeclared_note`).

* `child_entries`: `[argv | {"argv": argv, "imports": [...], "data": [...]}, ...]`, each argv as `ctx.child`'s argv
  starts: `[None, <options>, <script>, ...]`, `[None, <options>, "-m", <module>, ...]` or `[None, <options>, "-c",
  <code>]` (None: the configured interpreter). A call matches the longest declared entry its argv starts with (the
  call may add arguments). In the real regime a call that matches none is the plugin's error (`plugin_error`, section 3;
  the call raises `gates.PluginError`, a `GateError`; in the verifier the child is not run and its result carries
  `error`).
* `child_imports`: modules the prelude imports before the entry runs (the imports the entry makes inside its functions;
  its top level's own imports may be listed too). An entry's dict form adds imports and data of its own.
* `child_data`: the works' own files and folders its children open (a child's data are the works' files, never the
  hidden folder), each by a path relative to
  - the folder of the plugin's own top-level package: `"catalogue/catalogue.json"` (named `"<package>/<path>"`),
  - the folder of another top-level package: `{"package": "mscell", "path": "benchplan_data.json"}` (named
    `"mscell/<path>"`),
  - an asset folder the configuration names under `assets` (section 1): `{"asset": "cell_arm_model", "path":
    "panda.xml"}` (named `"asset:cell_arm_model/panda.xml"`), or the whole folder with `"path": "."` (named
    `"asset:cell_arm_model"`). In the session the folder is readable by the parser account by name (the install
    contract, root row `install_contract_by_name`, which also checks that every asset key a plugin names is
    configured); the verifier gives that account a named read entry on it as on the package roots. A plugin that
    names a key the configuration does not hold is refused when the service loads it in the real regime (a note in
    the development regime).
  A folder stands for every regular file below it. **There is no form for the hidden folder**: `{"hidden": ...}` is
  refused when the plugin is loaded, in both regimes, with the text `there is no child_data form for the hidden
  folder: hidden values reach a child by stdin only; ...`. A gate that needs hidden values gives them to its child on
  stdin (`ctx.child(..., stdin=...)`).
* `child_limits` (GATE or FACILITY; an entry's dict form may state its own `"limits"`): `{"mem_bytes": <bytes>,
  "cpu_s": <seconds>}`, the smallest address space and CPU seconds the plugin's calls give that entry. **Required in
  the real regime** for every plugin that runs a child (the load error names the plugin and the key). The boot
  self-test runs the entry under them (in the development regime an entry without them runs at the configuration's
  `child_limits.max_mem_bytes` and 300 CPU seconds, with a `child_declaration_note` naming `child_limits`). A call below
  them (`ctx.child` / `fctx.child` with a smaller `mem_bytes` or `cpu_s`; a call without `cpu_s` counts the
  configuration's `child_limits.cpu_s`) is the plugin's error in the real regime (`plugin_error`, section 3) and a
  `child_limits_note` in the development regime.
* `child_wall_s` (GATE): the sum of the wall guards (`timeout_s`) of the `ctx.child` calls one run_gate makes. The
  works run a child that ended by a limit or a crash once more, so the gate's wall limit (`GATE["timeout_s"]`, at most
  `gate_timeout_s`; a gate without `timeout_s` has `gate_timeout_s`) must be at least
  `2 x child_wall_s + gates.CHILD_WALL_MARGIN_S` (60 s, the works' own copying of the hand-in into each child's job
  folder and the gate's own work): checked when the service loads the gate, the error names the numbers (`stage 2
  (...): the gate's wall limit 4500 s ... does not cover two runs of its children and the works' margin: 2 x
  child_wall_s 3600 s + 60 s = 7260 s`); in the development regime a limit short only by the configuration's ceiling or
  by the margin is a note. A `ctx.child` call whose wall guard passes what is left of the declared sum is the plugin's
  error (`plugin_error`, section 3), never the agent's.

**The prelude and its mark.** Every call of a declared entry runs through the works' prelude (`msworks/prelude.py`,
standard library only). A plugin's call form (`gates.prelude_argv`) is `<python> <the entry's options> prelude.py
<spec> <the entry's arguments>`; the works' launcher takes the spec (the declared paths, the asset folders) off the
command line before it starts the program, which other accounts can read (`/proc/<pid>/cmdline`): the program runs as
`<python> <options> prelude.py - <arguments>` with the spec in its environment (`MSWORKS_PRELUDE_SPEC`, which only the
parser account and root can read; the prelude takes it, and the status pipe's number, out of `os.environ` before the
entry runs, so no program the entry starts inherits them; the process's initial environment block, which
`/proc/<pid>/environ` shows to the same account and root, keeps it for the life of the process: the spec leaves the
command line, not the process); the launcher's own spec goes the same way (`MSWORKS_LAUNCH_SPEC`). Before the entry's code runs, the
prelude, as the parser account, (1) reads and compiles the entry's script (or finds its module, or compiles its code),
(2) imports `child_imports`, (3) opens every `child_data` file by name, a folder walked whole: every file below it,
links followed and their targets opened (a linked folder walked once), so that a dangling link or one whose target
the parser account cannot read fails here (`data <name>/<relative path> <errno name>`, the works'); only then it writes the mark
`P` ("prepared") on the launcher's status pipe and hands over: the entry runs as `__main__`, `sys.argv` as it would
see it, its own folder first on `sys.path` when its options have neither `-I` nor `-P` (the prelude's own folder is
removed). Nothing of the hand-in has been read before the mark (the prelude reads neither stdin nor the job folder).
When a step fails the prelude writes `F<reason>` and ends: `entry_unreadable`, `entry_invalid`, `entry_missing`,
`import <module> <exception>`, `data <name> <errno name>`.

**What the entry can ask the prelude for**, so that it opens no works file itself after the mark: the module
`msworks_prelude` (in `sys.modules`; no file of that name exists, so `import msworks_prelude` raises ImportError when
the program runs outside the works, e.g. in its own tests):

```python
try:
    import msworks_prelude                      # started by the works: the files are open already
    raw = msworks_prelude.read("mskit/catalogue/catalogue.json")
except ImportError:                             # run by hand: open it by path
    raw = open(os.path.join(HERE, "catalogue", "catalogue.json"), "rb").read()
```

`names()` (the declared names), `path(name)` (the absolute path the works resolved), `read(name)` (a declared file's
bytes, from the descriptor the prelude holds), `open(name)` (a binary file object over them), `fd_path(name)`
(`/proc/self/fd/<n>` for a library that wants a path), `files(name)` (the files the prelude opened below a declared
folder), `read(name, rel)` / `open(name, rel)` (a file below a declared folder, `rel` one of `files(name)`, e.g.
`msworks_prelude.read("asset:cell_arm_model", "panda.xml")` or `read("mskit/catalogue", "modules.json")`),
`PREPARED` (True), `MODE` (`"run"` or `"selftest"`) and `SELFTEST` (`MODE == "selftest"`), and
`loading(path)`: the entry is about to give the works file `path` to a native loader (below).

**A declaration that is not complete is the works' failure, and the works can tell, from the end alone.** After the
mark the prelude watches the entry with an audit hook (an aid, not the proof): a read open made by Python code in the
entry's own process that cannot succeed (the path is missing or the account cannot read it), of a path outside the
child's job folder, is reported on the status pipe as a line `U<kind> <errno name> <path>` (at most 8;
`ChildResult.undeclared` = `[{"kind", "why", "path"}]`). The path's kind: `data` (a declared file, or below a declared
folder: a file missing there is the works'), `asset` (below a configured asset folder), `package` (below the entry's
own folder or a folder of `sys.path` outside the interpreter's), `interpreter` (below the interpreter's own library
folders: the standard library and the site folders of the environment and of its base installation, as sysconfig
names them; not the rest of its prefix), `other` (anywhere else). These lines are logged and **decide nothing**: a library tries paths and handles the
failures itself (a material library an OBJ names, a package's metadata). What decides is the **cause**: when the
exception that ended the entry is an OSError with a file name or an ImportError, the prelude writes one line
`C<kind> <errno name | ImportError> <path | module>` (`ChildResult.cause`; kind `import` for an ImportError, its module
the exception's name; kind `job` for a path in the child's job folder, the hand-in's own). A child that ends by a crash
after the mark (the row "any other non-zero exit" below) whose cause is of the kind `data`, `asset`, `package`,
`interpreter` or `import` ends **`works`, reason `undeclared:<kind>`**, one run (section 3: void twice, then charged;
never a closed chain). Any other crash stays the hand-in's: an exception of another type (a KeyError on the hand-in's
data, a library's own error that wraps the failed open), a cause of the kind `other` or `job` (a parser that follows
a path the hand-in named outside the works' trees). **A parser never forms a path below a declared file or folder,
an asset folder, a package's folder or the interpreter's library from a name the hand-in gives** (a mesh file a
description names, a module a hand-in asks for): the cause rule judges where a path lies, not who chose it, so such a
path that fails ends as the works' fault (`undeclared:<kind>`: void twice, then charged) instead of the hand-in's
finding. A parser that must resolve a hand-in's name against the works' files looks it up in what it was given
(`msworks_prelude.files(...)`, a catalogue it read) and reports a name it does not know as the hand-in's finding. A
child that survives what it reported (it caught the failure
and ended well) ends `ok`; the service logs `child_undeclared_need_note` (with its `undeclared` and `cause`). An end
by a published limit stays that limit. The service logs a `works` end with its `undeclared` list and its `cause`
(`child_works_end`).

**What the watch cannot see, and where the proof is.** The audit hook sees only opens made by Python code in the
entry's own process. It cannot see opens made by native code (the simulator's model and mesh loader, a CAD kernel's
file reader) nor opens made by processes the entry starts: such a failed open ends the entry by that library's own
error, which is the program's crash (`limit crash`, the hand-in's finding). No tracing of system calls is built. What a
child may read of the works is therefore proved **before any hand-in is read**: (a) the walk before the mark opens
every declared file and every file below every declared folder, links followed and their targets opened (a dangling
or closed link is `unprepared`, the works'); (b) a failed open below a declared folder after the mark is the kind
`data` (the works'); (c) **an entry that gives works files to a native loader loads every one of them in its self-test
mode**: every module model of a catalogue, the cell arm's model, whatever a real run of it can load, each announced
by `msworks_prelude.loading(path)` just before the native call, so that the boot self-test proves them as the parser
account under the gate's declared limits. A file that cannot be opened then fails the START of the service, the file
named. The package's own test compares what the self-test loaded (the `child_selftest_loaded` lines of the boot log)
with what the package holds, and its interface lists it.

How an entry does (c):

```python
try:
    import msworks_prelude                      # started by the works
except ImportError:
    msworks_prelude = None                      # run by hand (its own tests)

def load_models(paths):                        # every works file a run can give the native loader
    for p in paths:
        if msworks_prelude is not None:
            msworks_prelude.loading(p)          # opens it once as this account, writes "L<path>"; OSError names it
        models.append(mujoco.MjModel.from_xml_path(p))

if msworks_prelude is not None and msworks_prelude.SELFTEST:
    load_models(all_catalogue_models())         # the boot self-test: the entry's top level, every model loaded
```

In self-test mode the entry's top level runs under `__name__ == "__msworks_selftest__"` (`msworks_prelude.MODE ==
"selftest"`); it may load and check, it must not do a job's work (there is no hand-in). `loading(path)` opens the file
by name as the parser account (an OSError naming the file when it cannot, which ends the self-test with the cause
`C<kind> EACCES <path>`), writes `L<path>` on the status pipe (at most 512 lines and 48 KiB) and returns the absolute
path; the worker keeps one `child_selftest_loaded` line per file in `service.log` (`entry`, `run`, `path`), and the
self-test's line carries `loaded` (their number) and `cause`.

**The boot self-test.** At every service start, before the service reports ready, the worker starts every distinct
declared entry (program, imports, files and limits) of every gate and facility once as the parser account, confined as
any child, under the entry's declared `child_limits` (address space and CPU seconds; else the ceilings), the works'
self-test wall guard (`worker.SELFTEST_WALL_S`, 300 s) and the environment of every child (`PATH`, `HOME`, `TMPDIR`,
`LANG`, the configuration's `child_env`, the numeric pins), with no hand-in and no hidden data, in the prelude's
self-test mode: the three steps, the mark, then the entry's
top level under another `__name__` than `"__main__"` (its imports and definitions, never its work: an entry does its
work under `if __name__ == "__main__":`; inline code is compiled, not run), and the line `msworks-child-selftest-ok`.
An entry that fails is tried once more; a second failure writes the ledger's `fault` and `closed` lines (code
`child_selftest_failed`: an error of the task, no agent input involved) and **fails the service's start**: the starter
(`run_service.py`) exits 1 and prints `works service: failed to start: the boot self-test of the parser children
failed: <gate or facility>: ended before the mark (data <name> EACCES)` or `...: its top level ended with exit 1 on
asset EACCES <path>` (a cause), `... while loading <path>` (the last file announced) or `... exit 1: <the last line of
its error output>` (the reason travels on the supervisor's start pipe), the supervisor leaves its note
(`selftest_failed`) and ends. `service.log` holds one `child_selftest` line per run (`entry`, `run`, `program`, `ok`,
`prepared`, `prelude_error`, `wall_s`, `mem_bytes`, `cpu_s`, `undeclared`, `cause`, `loaded`), one
`child_selftest_loaded` line per announced file, and
`child_selftest_passed` or
`child_selftest_failed`. The configuration's `start_timeout_s` (default 900 s) bounds the starter's wait.

**What a child's end means** (`ChildResult.outcome`, `gates.classify_child`) is decided by the launch protocol and the
child's own resource use, never by what it printed:

| end | outcome | runs |
|---|---|---|
| exit 0 within its output cap | `ok` | 1 |
| the launcher could not start the program (its status pipe: `launcher_program_missing`, `launcher_program_unreadable`, `launcher_exec_failed`, `launcher_privileges`, `launcher_confinement`, `launcher_launcher_failed`, `launcher_died`) | `works` | 1 |
| a declared entry that ended before the prelude's mark (any end, a kill included) | `works` `unprepared:<the prelude's reason>` (`unprepared:ended` when it wrote none) | 1 |
| the works' wall guard; the asker gone; no exit status | `works` `wall_guard` / `cancelled` / `no_status` | 1 |
| SIGKILL, SIGTERM, SIGHUP or SIGINT with CPU time well below `cpu_s` and peak memory below half of `mem_bytes` | `works` `killed` | 1 |
| ended by its own CPU-second limit (SIGXCPU, or SIGKILL with its CPU time at the limit) | `limit` `cpu_s` | 2 |
| a kill at a peak memory of at least half of `mem_bytes`; the prelude's `M` (the entry ended by a MemoryError) | `limit` `mem_bytes` | 2 |
| output over `out_bytes` | `limit` `out_bytes` | 2 |
| SIGXFSZ | `limit` `file_size` | 2 |
| any other non-zero exit or signal after the mark, when the exception that ended it (the prelude's cause line) is a failed open or import of kind `data`, `asset`, `package`, `interpreter` or `import` | `works` `undeclared:<kind>` | 1 |
| any other non-zero exit or signal after the mark (or, for an undeclared program of the development regime, after its start) | `limit` `crash` | 2 |

A child's peak memory (`maxrss_bytes`, the "half of `mem_bytes`" above) is the program's own from its start as a
program: the launcher, a fresh interpreter of small resident size, forks once and the fork execs the program, then
waits for it, writes its peak on the status pipe (`R<kB>`, after everything the program wrote there) and ends with
the program's exit status or signal (`maxrss_of` "program"). Exec'd directly, the program would carry the high-water
mark of the process that started the launcher (the kernel keeps it across an exec), so a child killed from outside
by a large worker or test process would read as the hand-in's `limit mem_bytes`. When the launcher could not tell
the peak (its group was killed) the launcher's own figure is used (`maxrss_of` "launcher"). The program runs as the
launcher's child in the same process group (one process more of the 64).
A hand-in whose text ends up in an error message therefore cannot change its crash into a fault of the works. The
launcher's own exit codes: 93 launcher_failed, 94 program_missing / exec_failed, 95 program_unreadable, 96 privileges,
97 confinement. `ChildResult` also carries `cpu_s_used` and `maxrss_bytes` (the child's own usage). A child that ends
`works` is logged (`child_works_end` with its reason, exit status, CPU time, peak memory and `prepared`).

## 16. The re-computation and the works' health in the verdict

* A re-computation's children run under `VERIFY_LIMIT_FACTOR` (10) times the session's CPU-second and address-space
  limits: `vctx.child` applies it (a plugin passes the session's numbers; `ChildResult.limits` holds the wider ones,
  `session_limits` the session's). The address space is the smaller of ten times the session's and the hard
  address-space limit the verifier's own process has (a process that cannot raise its hard limit, as root in a
  container usually cannot, could not give a child more; the launcher would refuse and the verdict would be a task
  error), never below the session's own: a verifier whose hard limit is below the configuration's ceiling
  `child_limits.max_mem_bytes` ends at its start, before anything is re-computed, with the error of the grading
  environment `verifier_address_space`. `ChildResult.limits["mem_rule"]` is `factor` or `hard_limit`; the verdict's
  metrics `recompute_mem_hard_limit_bytes` (0 when unlimited), `recompute_children_mem_at_hard_limit` and
  `recompute_children_mem_factor` say which was used. The wall guard is scaled too, by `VERIFY_WALL_FACTOR` (4): a guard the session's
  host met is not met first by a slower or loaded verifier host (its end would be an error of the task); 4 rather
  than 10 because the guard also bounds how long a stuck child holds the verifier (the same review run twice on one
  loaded host took twice the CPU time once), so a stuck child of the largest guard (`max_timeout_s`, 3600 s) ends
  within four hours. `ChildResult.limits["wall_guard_s"]` holds the scaled guard, `session_limits["wall_guard_s"]`
  the session's.
* Every line that ends an attempt records its stage's children since the stage's last such line
  (`detail.children`: `children`, `runs`, `second_runs`, `works`): a gate line, a void `fault` line, and for a charged
  fault the gate line (the deployment: its charged `fault` line). The verdict sums them over gate and fault lines, so
  `session_child_works_ends` equals the service log's `child_works_end` lines of attempts. A gate line run on a submit
  also holds the published limits that ended its children (`detail.child_limit`). A gate line with `child_limit` is not re-computed (its snapshot's digest is still checked):
  the session's limit finding stands (metric `recompute_skipped_limit`, per stage too). The metric
  `gates_with_child_limit` counts every gate line of the session with `child_limit`, passed or not, and the diagnostic
  names the number when it is not 0: measurements that did not complete, which are findings, not faults of the works
  (`episode_clean` and the score do not read it).
* A re-computation agrees when `|q - q_ledger| <= score.q_tolerance` (0.02; the configuration may set 0 to 0.1); the
  ledger's `passed` and q then stand. A larger difference is `recompute_mismatch`, an error of the task.
* The verifier compares the sha256 of the configuration it reads with every `service_start`'s
  `detail.config_sha256`: a session run under other bytes is the error `config_mismatch`.
* The verifier refuses (`verifier_layout`, before it locks anything) a package root that holds the record, the hidden
  folder or the key file, and a package root that is or lies in a system folder (`/`, a top folder, `/usr`, `/etc`,
  `/proc` ...): the parser account keeps a read entry on every package root.
* Metrics (beside the earlier ones, whose names are kept: `works_faults`, `works_faults_charged`,
  `works_fault_shifts`, `child_writes_confined`, `verify_child_writes_confined`, `verifier_locked`,
  `child_second_runs`, `service_ended_note`, `stage_NN_<key>_void`, `stage_NN_<key>_charged`):
  `facility_<name>_starts` and `facility_<name>_deaths` (process starts; starts after a death of the previous
  process, from the ledger's `facility_start` lines, `detail.after`), `stage_NN_<key>_children`,
  `stage_NN_<key>_child_second_runs`, `stage_NN_<key>_recompute_skipped_limit`, `session_child_second_runs`,
  `session_child_works_ends`, `recompute_skipped_limit`, `recompute_q_tolerance`, `verify_numeric_pins`.

## 17. A facility's own faults; process ids

`fctx.fault(code, why="")` reports a fault of the facility itself; `code` is one of `facility_host.FAULT_CODES`
(`facility_internal`, `cell_wall_guard`, `facility_wall_guard`, `facility_instrument`, `facility_render`,
`facility_state`; another code raises ValueError). It returns True when it counted (an attempt or a kit of its stages
was in progress: void, free twice per stage, then charged as failed, as every fault that follows an agent's request):
the plugin then ends its process (`os._exit(0)`) and a fresh one takes over. False: nothing was in progress; it is
logged and the process goes on. `fctx.last_fault_outcome` then holds the works' decision (`"void"`, `"charged"`,
`"closed"`, None) and the next process finds it in `fctx.restart` (`{"after": "first" | "stop" | "death", "fault":
{"code", "outcome", "stage", "attempt", "seq", "t_session_s"} | None}`, the facility's last counted fault, also when the
works counted it at the process's death). **A fault is named once**: the context of the first process started after
the fault holds it, every later start finds `"fault": None`; the works keep it on disk
(`<state_dir>/state/facility_faults.json`, the service account's), so a worker's restart between the fault and the
next start does not lose it, and a restart after it was told does not repeat it. In the deployment stage `"charged"` means: the attempt stays in progress,
seal the shift as it stood, count it and go on (section 3). Every facility process the worker starts is logged with
its process id (`service.log`, kind `facility_spawned`: `facility`, `pid`, `start`, `after`).

## 18. The install contract (by account name)

Every plugin root, every child entry's program, and every asset a facility or a child opens must be readable BY NAME
by the service account (`accounts.service`) and the parser account (`accounts.child`): the works drop every
supplementary group when they switch to these accounts (the worker, the facilities and the children run with their
primary group only), so a read that rests on a group fails. Image layers do not keep POSIX ACLs: the task's setup sets
the per-account ACL entries at run time (e.g. `setfacl -R -m u:<service>:rX,u:<parser>:rX <root>`) before it starts
the works, and the task's verifier does the same for the parser account on its own copy. The boot self-test (section
15) and the root checks prove it in the image: `bash tests/root/run_root_checks.sh --install <the task's works.json>`
(as root, in the task image, after the setup's ACLs) loads the task's own configuration in the real regime and checks
`install_config_loads`, `install_declarations` (every gate and facility declares its children; also as any account
with `--dev`), `install_contract_by_name` (the plugin roots, the prelude, every declared entry's program and every
declared works file open as the parser account by name, the plugin roots as the service account too) and
`install_selftest` (every declared entry passes the boot self-test as the parser account under the works' launcher,
its declared `child_limits`, the self-test's wall guard and the configuration's `child_env` with the numeric pins,
through the install's own prelude). `install_contract_by_name` also opens every configured asset folder and its files
as the parser account and names an asset key a plugin uses that the configuration does not hold.
`install_agent_account` (as root) switches to the agent's account (the configuration's `accounts.agent`) WITH the
agent's own supplementary groups (`os.initgroups`: the agent's real processes keep theirs; the works' own accounts
are tried with every group dropped, as the works run them) and checks that it can write nothing below a package
root, an asset folder, the works' configuration (the file and its folder), the state folder and the hidden folder
(it tries to create a file in every folder and to open every file for writing, writing nothing); that it can open
nothing below a package root, an asset folder, the hidden folder, the secret file or the state folder (it lists
every folder and opens every file of those trees, as the agent); that the agent's account owns no path of those trees (an owner may
change its modes and then write); and, for every root, that no folder above it up to `/` is the agent's or lets the
agent rename or replace the root's entry (write and search on the folder, unless it is sticky and the entry is not
the agent's). With `--dev` and no root `install_agent_account_static` judges the same from owners, modes and ACL
entries (a file counts as readable when the account has read on it and search on every folder above it, so a 0711
root with readable files fails; SKIP when the account does not exist where it runs); module `tests/root/agent_reach.py`
holds both forms. On the dummy layout (no `--install`) the package root and the asset folder are laid out as the
task image does (root's, closed to every account but the service and parser accounts, which keep named read entries;
the agent's client library is a separate copy), the row `agent_account_bounds` checks the agent's account there, and
the rows of the verifier's lock lock the asset folder as well and open it as the parser account (its named entry) and
as the runner account (closed out). The agent's account is given only the client library (`given/lib`); the
packages and the asset folders are the works' business. `child_env` reaches the worker's own
environment too (a plugin that imports a GL-dependent module at its top level loads it in the worker).
The supervisor makes itself a child subreaper (orphans of children are reaped whatever the sandbox's first process
is) and raises its open-file soft limit to its hard limit (a kit's delivery opens thousands of files);
`verify.evaluate` puts the caller's `plugin_path` before the configuration's on `sys.path`.

## 19. Development-only switches

No context attribute or configuration key of the works replaces a sealed input. The switches below exist for the
development regime only; the real regime refuses each (tested in `tests/test_child_outcomes.py`, `tests/test_children.py` and earlier tests):

| switch | development regime | real regime |
|---|---|---|
| `--dev-root R` (service) / `require_regime="dev"` (verifier) | every path under R, the current account | not given: root, the three accounts; a dev-regime ledger fails the verifier's regime check |
| `handin_access: "shared"` | gates may read the frozen hand-in in the worker | configuration error |
| `child_write_confinement: "off"` | children's writes unconfined | configuration error |
| a short `gate_timeout_s` below two child runs and the margin | a note (`child_wall_note`) | load error with the numbers |
| a gate or facility that does not declare its children | a note (`child_declaration_note`); its undeclared children run without the prelude (`child_undeclared_note`) | load error naming the missing keys |
| hardening steps the host cannot do (capability trim, account separation, the child account) | listed in `service_start.detail.skipped` | required (seccomp, accounts) |
| an asset key a plugin names that the configuration does not hold | a note (`child_declaration_note`, `asset <key>`) | load error naming the key |
| an entry without `child_limits` | a note (`child_declaration_note`, `child_limits`); the self-test runs at the ceilings | load error naming the plugin and `child_limits` |
| a call below its entry's declared `child_limits` | a note (`child_limits_note`) | `plugin_error` (void twice, then charged) |

**The strict switch** (the environment variable `MSWORKS_DEV_STRICT=1`, read by the worker and by `verify.evaluate`
in the development regime only; `gates.STRICT_ENV`): every development-regime leniency of the declarations becomes
the real regime's failure, so that a package's own works tests see what the image would: a plugin with a missing
declaration key and every `child_declaration_note` (a missing `child_limits` included) is refused at load (the
service does not start), a call that matches no declared entry or lies below its declared limits is `plugin_error`
(`gates.PluginError`; in the verifier the child is not run), and a child whose prelude's watch reported a failed open
of a works kind ends `works` (`undeclared:<kind>`) even when it ended well. Set it in the environment of the test run
that starts the service (the service's processes inherit it). The real regime ignores it.

## 20. The works' test harness for other packages' tests (`msworks.testing.harness`)

A package whose tests run its plugins inside a development-regime works service imports the harness by name:

```python
sys.path.insert(0, <the folder holding msworks/>)
from msworks.testing.harness import Service, dummy_table, evaluate_dev, wait_for, Works, WorksError
s = Service(short_folder)                 # a configuration on the dummy plugins; keyword arguments change it
s.start()                                 # its own process group, the group id recorded at start
...
s.stop()                                  # by that id
```

The module stops its services itself, however it was loaded (imported by name, or from its file by path): every
service it starts is registered, and the registered services are stopped at the interpreter's exit and when the
process gets SIGTERM or SIGHUP (the handler stops them, then hands the signal to the handler that was there before,
or ends the process as the signal asks). `stop_all_services()` stops them on demand (a test framework's own
finalizer). `short_folder()` gives a folder below `MSWORKS_TEST_TMP` short enough for Unix socket paths. This
package's `tests/conftest.py` re-exports the same names (one registry) and adds pytest's per-test finalizer; loading
that file by path still works, but the harness is the supported form.


`modes_setup(practice=True, allowance=None, cell=..., practice_module=...)` gives the keyword arguments of `Service`
for the dummy table with stage 03 recording each kit's run (`modes ["live"]`, as in the task's table) and the dummy
practice facility (section 21).

## 21. Stage 03: a kit's run, kits never begun, practice (the practice facility's contract)

At stage 03 the engineer drives the graded cell itself, through the cell's wire, by whatever means it chooses (call by
call, its own code that it runs, a policy it trained); the works run no assembly program of the engineer and serve no
other way of working a kit. What the works add at stage 03 is the record that a kit's run began, the rules of a kit
never begun, and practice runs on a facility of their own.

**The stage table.** A stage charged by kits may name `modes` and, with it, `practice`. `modes` is the table's key
for "this stage records each kit's run"; the one value it may hold is `["live"]` (`machine.KIT_MODES`; any other
value is refused when the table loads). `practice` is `{facility, kits, sim_s, frames[, run_sim_s, run_frames,
purpose]}`: the practice facility's name, the number of practice kits, the simulated seconds and camera frames of the
allowance in all, the cap of one run (by default the allowance) and the one purpose the practice facility may draw
(by default `machine.PRACTICE_PURPOSE`, `cell/practice`; a table without `purpose` loads as before). A facility entry
may say `practice: true`: it serves exactly the stage whose `practice` names it and gates nothing. The task's table
(`make_config.STAGES`, what `make_config` writes) names at stage 03 `modes ["live"]` and `practice {facility:
practice, kits 24, sim_s 10800, frames 5400, run_sim_s 1800, run_frames 900}`, with the facility `{name: practice,
socket: practice.sock, module: mscell.practice, stages: [3], practice: true}`; the integration build sets the
allowance's two numbers with `make_config --practice-sim-s / --practice-frames` (section 9), and the manual and
`status()` print the table's numbers. `make_config --stage03-plain` writes stage 03 without `modes` and
`practice` and without the practice facility (`make_config.plain_stages()`: the table the reference chain's kept
ledger was written under). A stage that names neither behaves as before in every rule: the kept ledger of the
reference chain replays on the plain table to the state of before, field by field, and the same lines are refused on
the task's table at the judged kit without its run's line (`tests/test_modes_rules.py`).

**A kit's run begins at the engineer's `start` (the order of calls).** (1) The works make the kit at its release
(the `kit` line, charged then). (2) The engineer calls `start` on the graded cell. (3) The cell, BEFORE it builds
anything of the kit's run (no layout, no state, no draw of the run), calls `fctx.run_begin(stage, attempt)`; the
works write the kit's `mode` line `{attempt: n, detail: {mode: live, by: start, facility}}` and answer `{stage,
attempt, recorded: true, already: false}`; a second call for the same kit answers `already: true` and writes nothing
(the line never changes); a stage that records no runs writes nothing and answers `recorded: false`. (4) Only then
does the cell build and serve the run. So the ledger holds, before anything of the run exists, the kit's line and
its mode line; a kit's layout is never seen before the kit's run is recorded. Refused: `not_on_the_bench` (not the kit in
progress), `release_in_review` (a release under its gate will replace this kit: it begins no run now, nothing was
charged; it begins again only if the release fails), `practice_running`, `manufacturing`, `window_closed`,
`session_over`, `not_open`, `works_fault_closed`, `bad_params` (a call that names any other way of beginning); a
practice facility's call is `forbidden`. It is not the agent's move (the kit was charged at its release). The machine
refuses a judged gate line (any items but `kit_abandoned`, `kit_replaced`, `works_fault_charged`) of a kit without
its mode line, and `fctx.report` refuses such a report first (`run_not_begun`). In such a stage a kit "in progress"
for the works' faults is a kit whose run has begun: a fault of its graded facility while the kit on the bench was
never begun counts nothing (logged `facility_fault_not_counted`), and a worker restart leaves a made kit that never
began on the bench (a kit whose on_kit hook was running is void as before).

**A kit never begun.** When a new release replaces a kit whose run never began, its `kit_replaced` gate line carries
`detail.unused: true` and the kit leaves the stage's count (`attempts_counted` = used - void - unused); the submit of
a release counts the kit on the bench so when it checks `no_kit_left`. `order_kit()` on a kit never begun is refused
`kit_not_begun` before anything (no line, no charge, no move). A kit begun counts as before (abandoned by
`order_kit`, replaced by a release).

**A give-up while the kit never began.** When the graded facility of such a stage cannot be kept in service
(`facility_max_starts` failed starts or `facility_quiet_deaths` quiet deaths) while the kit on the bench had not
begun, the give-up charges nothing and voids nothing: a `fault` line `{items: [facility_unavailable], detail:
{giveup: true, facility}}` with no attempt is written so the record shows it, the facility is held until the agent's
next move on one of its stages, and the stage's give-ups are counted (`status()` stage field `facility_giveups`;
verdict metric `works_facility_giveups` and the per-stage `<key>_facility_giveups`). More than `FAULT_LIMIT` (2)
give-ups at one stage makes the episode not clean.

**The practice facility's contract** (the one place it is written; the cell's practice facility is built on it).
- *Its entries.* The configuration's facility entry `{name, socket, module, stages: [3], practice: true}`, named by
  the stage's `practice.facility`; the module is a facility plugin (section 4) whose `start(fctx)` returns the
  facility. It serves only that stage and gates nothing: its `fctx.report` and `fctx.run_begin` are `forbidden`.
- *A run, in order.* On the engineer's `start` the facility calls `fctx.practice_begin(detail=None)` BEFORE it builds
  the run -> `{stage, n, release_sha256, limits {sim_s, frames}}`; the works write the `practice` line `{at: kit, n,
  release_sha256[, kit_sha256, run_key_sha256]}` (`n` the next number; the release is the design in force; `detail`
  may name the two 64-hex digests). Refused: `practice_running` (one practice run at a time), `graded_run` (a graded
  kit's run has begun and its gate line is not written), `practice_spent` (no kit, time or frames left),
  `no_release`, `not_open`, `window_closed`, `session_over`, `works_fault_closed`, `bad_params`. The run then stays
  within `limits` (the run's cap or what is left of the allowance, whichever is smaller) and ends with
  `fctx.practice_end(n, end, sim_time_s, frames, would_pass=..., mates_fastened=..., mates_total=...,
  safety_events=..., units_lost=...)` -> `{stage, n, refunded, practice}`; the works write `{at: end, n, end,
  sim_time_s, frames, refunded[, would_pass, counts]}`. The ledger's `end` is one of `machine.PRACTICE_ENDS`; what
  a FACILITY may give is `machine.PRACTICE_FACILITY_ENDS`: the engineer's ends `finish`, `budget`, `safety`,
  `session_end`, `stopped`, `abandoned` (they add the run's time and frames to the stage's sums) and ONE refunded end,
  `works_fault` (a fault of its own instrument). `facility_died`, `facility_unavailable`, `worker_restart` and
  `service_ended` are written by the works alone, which see them, and `over_cap` is the works' own recording (below):
  a facility that gives one of these five is refused `bad_params` before anything is written, and nothing of the run
  changes. A refunded run gives back its simulated time and its frames, never its place among the practice kits
  (the kits' count bounds practice whatever the ends are: after `kits` runs, refunded or not, `practice_begin` is
  refused `practice_spent`); the verdict counts the refunded runs (`refunded_runs`, `ends`). While a practice run is
  open a graded kit's `run_begin` is refused `practice_running`; while a graded run is in progress `practice_begin`
  is refused `graded_run`: one run in the works at a time.
- *The allowance.* What it counts: practice kits (runs begun), simulated seconds and camera frames, summed over the
  runs (refunded runs give their time and frames back). The task's table: 10,800 simulated seconds, 5,400 frames, 24
  practice kits, a run's cap 1,800 s and 900 frames. The sums are checked against the allowance when a line is
  written and when the ledger is replayed. A report beyond the run's cap is not refused: it is recorded at the cap
  (each of `sim_time_s` and `frames` clamped to its limit), the end is `over_cap`, and the run is closed, so an open
  practice run never blocks the graded cell.
- *Refunds by the works.* The works end an open run themselves, refunded, when the practice facility dies
  (`facility_died`), when it cannot be kept up (`facility_unavailable`), at a worker's start (`worker_restart`), when
  the session's chain closes by a fault of the works (`works_fault`), when the service ends for good (`service_ended`,
  written by the last worker before the fault and the `closed` lines) and when the service is stopped
  (`service_ended`: SIGTERM to the worker makes it write the open run's end under the state lock before it ends; the
  supervisor kills a worker that has not ended `supervisor.WORKER_STOP_S`, 8 s, after it forwarded the stop). The
  facility itself reports its `session_end` and its `stopped` (the host's close). A practice line never charges,
  voids, holds or counts anything of the stage.
- *Its draws.* `fctx.draw_keyed(purpose, counters, n)` with the ONE purpose the stage's practice names
  (`cell/practice` unless `practice.purpose` names another); any other purpose, a graded kit's included, is refused
  `draw_purpose`, a refusal that changes nothing. A practice draw is keyed by the release digest written in the open
  run's `practice` line (not the design in force at the time of the draw) and carries a marker that keeps it from ever
  equalling a graded draw of the same purpose and counters. It is given nothing of a graded kit's (no layout, no
  graded draw, no state of the graded cell).
- *What it may write, and where.* Only its own folders, each keyed by its name and a SIBLING of the graded cell's:
  `fctx.state_dir(k)` lands under `state/__practice__<facility>/` (beside the stages' `state/<key>/`), and
  `fctx.cache_dir` is `<snap_work>/practice_cache/<facility>/` (`supervisor.practice_cache_root`, the service
  account's, 0700, made by the setup beside the works' cache `<snap_work>/cache/`, which stays the graded cell's; both
  are emptied when the service ends). A start, run and death of a practice facility leaves every file of the graded
  cell's state folder and kit cache byte for byte (tested by digests of both before and after).
- *Where a report may travel: two replies only* (the rule, in one place). A practice facility gives a report only
  as the reply of `inspect` (the state report; after a run's end, that run's end report until the next run begins)
  and of `finish` (the end report), each reply BEING the report (its keys at the top level of the result). A
  practice `step` that ends a run answers as a graded `step` does, without a report (the engineer reads the end with
  `inspect`), and a practice `status` carries none (it names a run's end under `run`, as the graded one does with
  `run.end_reason`). The works hold it from their side with two filters on a practice facility's replies (a
  refusal, a reply whose keys are within `{error, detail}`, goes out whole through both):
  (1) the replies of `inspect` and `finish` (`facility_host.PRACTICE_REPORT_METHODS`) are filtered whole
  (`facility_host.practice_report`, below); (2) from the top level of the result of EVERY OTHER reply the keys that
  belong to a report (`facility_host.PRACTICE_REPORT_ONLY_KEYS`: `report`, `ended`, `mates`, `would_pass`,
  `refunded`, `end`, `units_lost`, `units_dropped`) are stripped (`facility_host.practice_reply`), the rest of the
  reply goes out as it is, and the strip is logged (`practice_reply_stripped`, with the method and the keys). A graded
  facility's replies are never filtered by either. None of the graded cell's replies carries one of these keys at
  its top level except a graded `step` at a run's end (`report`) and `finish` (`report`); the graded `status`
  carries its report under `run` (`run.report`) after a run's end.
  *What the works cannot do:* read a facility's other replies for content, or a key nested below a result's top level
  (a practice `status` with a `run.report` would go out): that stays the practice facility's own test (its replies
  carry exactly the keys of the graded facility's) and the integration reading's, which lists every stripped key as a
  defect of the facility.
- *What its reports may tell.* The report (`facility_host.practice_report`) keeps only the keys `run` (with `n`,
  `sim_time_s`, `frames`, `limits`), `n`, `end`, `refunded`, `would_pass`, `sim_time_s`, `frames`, `mates` (per mate
  `mate`, `state` one of `waiting`, `open`, `engaged`, `fastened`, `fastened_off_position`, and `t_open_s`,
  `t_engaged_s`, `t_fastened_s`, a time or null), `safety_events`, `units_lost`, `units_dropped`, each with a value
  of its kind, and its texts of their form: `end` is one of `machine.PRACTICE_ENDS`; a mate's name is `mate.NN`
  (`facility_host.PRACTICE_MATE_NAME`: two digits or more, the cell's inspection names its items `mate.%02d`); a
  unit's name in `units_lost` / `units_dropped` is a name as the kit's format allows one
  (`facility_host.PRACTICE_UNIT_NAME`, `[A-Za-z][A-Za-z0-9_]{0,39}`, the kit's body-name pattern: a unit's root body
  carries the unit's name); a safety event's text is kept as the cell's `step` gives it (a graded run gives the same
  texts), at most `PRACTICE_TEXT_MAX` (200) characters. A list loses only what is wrong in it: an entry of a wrong
  kind is dropped alone, and a list longer than `PRACTICE_LIST_MAX` (64) is cut to its first 64; a value that is not
  a list is stripped. Every key, value and entry stripped is logged as `practice_report_stripped` with the method and
  what was stripped (`mates[].pose`, `units_lost[]`, `safety_events[64:]`). Stripped, not refused: a report is the
  engineer's answer to its own request, so refusing it would cost the engineer the practice run's information for a
  slip of the facility's, while stripping already keeps every pose, rest, grasp or distance from reaching the
  engineer through practice.
- *Its faults count nothing.* Its `fctx.fault` answers not counted (logged `practice_fault`), its death is no fault
  line, its failed starts never become `facility_unavailable` of the stage: after `facility_max_starts` failed starts
  (or `facility_quiet_deaths` quiet deaths) it rests (`status()["facilities"][name]["resting"]`) until a request to its
  socket that asks for something (not a poll), with no fault line, charge, hold or closed chain. It is never held,
  and no request to it releases the hold of another facility: a practice request is never a move.
- *Tested here with a double* (`dummy_plugins/practice.py`, which follows the two-reply rule: its `step` that ends a
  run answers the run's state and its test-only methods answer under `works_reply`;
  `tests/test_kit_runs_surface_and_practice_contract.py`, `tests/test_practice_report_paths_texts_and_ends.py`): a
  whole run, a report with keys outside the list (stripped and logged), the other replies' strip with a stand-in
  facility on a practice and on a graded entry, each text rule, the ends a facility may not give, 24 runs refunded or
  not and then `practice_spent`, a draw of another purpose (refused). The test with the cell's own practice facility
  on its real episode code belongs to the integration build.

**Which table the package's tests use.** The default service of the test harness (`testing/harness.py`
`dummy_table()`) is the PLAIN table (stage 03 names neither `modes` nor `practice`: every kit counts as made), and
most families run on it. The task's form exists beside it as `testing.harness.modes_setup()` (stage 03 `modes
["live"]`, with the dummy practice facility unless `practice=False`). The stage-03 rules that differ between the two
(a fault of the cell before `start` counts nothing; a kit never begun; a judged kit needs its run's line) run on the
task's form: `tests/test_modes_rules.py`, `tests/test_modes_service.py`, `tests/test_release_review_practice_and_giveups.py`,
`tests/test_kit_runs_surface_and_practice_contract.py`, `tests/test_practice_report_paths_texts_and_ends.py`, and, on
BOTH tables at the real thresholds, `tests/test_determinism.py::test_two_runs_same_ledger[plain|task]`,
`tests/test_faults.py::test_a_cell_death_during_a_kit_voids_it_and_a_new_kit_comes[plain|task_begun|task_not_begun]`,
`tests/test_faults.py::test_a_kit_hook_that_fails_voids_the_kit[plain|task]`, and in
`tests/test_one_charge_per_move.py` the plain table's cell that dies on every kit beside the task table's
`test_on_the_tasks_table_a_cell_that_never_comes_up_charges_nothing_and_its_give_up_waits_for_a_move` and
`test_on_the_tasks_table_a_cell_that_goes_down_after_a_kits_run_began_voids_that_kit_and_its_give_up_charges_nothing`
(on the task's table a give-up can only meet a kit never begun: the death of a begun kit's cell is counted when it
happens). The kept ledger of the reference chain replays on the plain table, where it was written.

**`status()` at a stage whose kits' runs are recorded.** The stage's entry adds `kits_begun` (the kits whose run
began, sorted), `kits_unused`, `facility_giveups`, `run_in_progress` (`{kit, since_s}` or null); a stage with practice
adds `practice` `{allowance {kits, sim_s, frames}, run_cap {sim_s, frames}, used {kits, sim_s, frames}, left,
refunded_runs, open}` (`open` `{n, since_s, release_sha256}` or null); the top level adds `running` (what runs now:
`{stage, key, run: "graded", kit, since_s}` or `{stage, key, run: "practice", n, since_s}`); a practice facility's
entry adds `practice: true` and `resting`. Nothing in it names a way of working a kit.

**The verdict.** The stage's progress entry adds `kits` ([{n, passed, counted, end}], `end` one of `passed`,
`failed`, `charged`, `abandoned`, `replaced`, `unused`, `void`, `in_progress`, `on_bench`) and, with practice,
`practice` `{kits, sim_time_s, frames, refunded_runs, open, ends, allowance}`; metrics below the stage's prefix
`kits_begun`, `kits_unused`, `practice_kits`, `practice_sim_s`, `practice_frames`, `practice_refunded`. No stage
charged by kits is re-computed; the verifier runs no assembly program; nothing of practice is ever charged.

**The review's level** is withdrawn: nothing declares one, and the works decide and pass none.

## 22. The manual's polls and the numeric pins

**The polls the manual prints.** The engineer's manual lists, per facility, the requests that are no move:
`worker.FACILITY_POLLS` (`status`, `ping`, `describe`, `help`) plus those of the facility's `FACILITY["polls"]` that
the facility ALSO declares printable in `FACILITY["printable_polls"]` (a list of names). A poll that is not declared
printable (a request of the works' own side, a privileged reading) is never printed; it stays a poll for the worker
(no move) all the same, and a printable name that is not a poll is ignored. A facility that declares no
`printable_polls` gets the four default polls printed only.

**The works' side: one constant.** `polls.WORKS_SIDE_POLLS` (`{facility: [polls]}`; today `{"site":
["get_state_privileged"]}`) names the polls that serve the works and never the engineer: never declared printable,
never printed. The kept list `tests/data/facility_polls_not_declared.json` names, for the task's facilities, the polls
not yet declared printable and the facilities whose module is not yet part of the packages; its test reads the works'
side from the constant and fails when a facility's poll is on no list, or when a poll of the works' side is declared
printable, and checks that the manual prints exactly the declared printable polls. The list is ONE-WAY: an entry that
a facility has since declared, or a module that has since come, does not fail it (so the suite does not depend on one
snapshot of the siblings).

**The integration build's report: `python -m msworks.polls <works.json>`** (`polls.report(cfg)`): for a
configuration as `make_config` writes it, JSON with `undeclared_polls` (every poll of a facility that is neither
declared printable nor of the works' side: `{facility, module, poll}`), `works_side_printable` (a request of the works'
side that a facility declares printable), `not_importable` (every facility module that does not import, with the
reason: a `MISSING:` placeholder or the import's error), `printed` (the polls each facility's row of the manual
prints) and `works_side`. Exit code 0 when the three lists are empty, 1 otherwise, 2 when the configuration cannot be
read. It is the exact reading for that configuration; the integration build's test holds it empty on its snapshot.

**The manual's generator names what it could not read.** `python -m msworks.manual <out> --config <works.json>`
prints one problem line on stderr (`msworks.manual: problem: facility <name>: the module <m> does not import
(<reason>) ...`) for each facility module it could not import (that row then prints the works' four polls alone)
and writes the manual; with `--strict` it exits 2 and writes no manual. `make_config --check-import` already reports a
facility module that does not load; `make_config --strict` makes that an exit 2 even under `--allow-missing`.

**The numeric pins** (section 14) include `OPENCV_FOR_THREADS_NUM=1` (OpenCV's parallel-for pool, read when the
library is imported): set with the others before any numeric import in the worker, every facility process, every
parser child and the verifier. A facility's report of its pins at start (log kind `facility_pins`) keeps each value
whole (up to 1,024 characters: `facility_host.pins_for_log`), so the root row `numeric_pins_in_processes` compares
the WHOLE value of every pin, the array library's long feature pin included.

## 23. No program regime at stage 03

The works run no assembly program of the engineer at stage 03 and have no program regime: there is no program
account, launcher, warden or run folder, and `run_program` / `stop_program` are no methods of the works (answered
`forbidden` and counted, as any other name). Stage 07's two forms (`declare_mode("program")`, `declare_mode("live")`)
are unchanged.
