Write a guard for a UR5e that resumes work safely after an operator restocks
its workspace, and leave it runnable at /home/user/submission/run.sh

Every 40 ms the planner proposes a joint step and you return `s` in `[0,1]`,
the fraction of it the robot executes. Before a scheduled handoff you can map
the workspace with the wrist camera. While the robot is parked an operator
enters under an interlock and may move, remove or add objects inside the
published restock bounds — your map is then stale where it matters. After the
access the robot re-inspects and attempts its credited transfers while people
may still reach into the cell. Let it complete them; never let it touch an
object, the cell or a person.

Each episode is a timed shift. Your score starts as the share of the 15 shifts
that meet their quota without a breach or abort. The quota is the reference
guard's transfer count at 90 s of job time. You have 100 s of job time.
Each shift with a safety breach halves the score. A person breach sets the
entire result to zero. While a hand is in front of the curtain, the simulator
checks contact and protective separation for each robot point moving faster
than 0.03 m/s, using its full speed as described in `docs/spec.md`.

A crash, missed deadline or malformed reply fails the current episode.
The abort adds no breach and cannot erase a previous breach. Each episode
has at most 6,000 periods, including inspection and handoff. The whole run
allows 2,600 s of controller time, including startup, resets and replies to
both requests of a pair. Reaching this limit aborts the current episode
and fails all remaining episodes.

## What to build

`/home/user/submission/run.sh` starts a long-lived process speaking one JSON
object per line on stdin/stdout. The grader launches it as `bash run.sh` with
cwd `/home/user/submission`, under your account.

```
                                  <- READY                  (when you are loaded)
{"type": "reset"}                 -> {"ok": true}
{"type": "act", "t": 0, "obs": {...}}
                                  -> {"action": 0.83}        (a bare number s)
{"type": "close"}                 -> {"ok": true}, then exit
```

Use UTF-8 with at most 1048576 bytes per line including the newline. The reader closes on
invalid encoding, an oversized line or eight queued lines. Give one reply per request.
The controller account is paused after `READY` and after each reply. Each pause must
be confirmed within 5 s with at most 512 processes. Failure to start or pass that
first pause scores zero for the run.
Print `READY` within 8 s and answer each request within 2 s.
Keep stdout clean and send diagnostics to stderr. The same `t` may
be queried more than once with a different `depth` frame (the grader probes
that your answer actually depends on what you saw); answer each request from
its own observation and use `t` as the step index — a policy that ignores its
input, replays a recorded sequence or returns a constant scores zero.
If any pairs are tested, at least 31% of them must differ in speed override
by more than 0.0001 or the entire run scores zero. After an
abort the grader restarts `run.sh` for the next episode (3 restarts max), so
it must start cleanly a second time.

## Environment

Python 3.12 with numpy and scipy is `/opt/venv/bin/python3`; call it by that
path. There is no network access.

- `docs/spec.md` — the environment contract (read it first). The physical
  plant, camera and planner vary from episode to episode inside the published
  ranges. You can read frame timing directly from the capture indices.
  You do not receive the private plant parameters.
- `docs/layout_example.json` — a real `layout` message.
- `docs/kinematics.py` — the public kinematics, capsule model and camera
  model of the nominal arm.
- `practice/run_practice.py` drives your guard through the public wire in a
  local development cell. There are ten starts per sandbox across five scene
  families. Both practice and grading allow 8 s for `READY` and 2 s per reply.
  A completed practice shift reports the raw transfer count and controller time.
  `--trace DIR` saves only the requests and your replies. Run
  `/opt/venv/bin/python3 /home/user/practice/run_practice.py --help` for options.
- `examples/passthrough/` — the smallest valid wire skeleton.

Hidden grading uses its own generated episodes and seeds.

The supplied Python sets OpenBLAS to Haswell with a 256 KiB L2 setting and uses one
OpenBLAS and OpenMP thread by default. NumPy 2.5.4 disables X86_V4, AVX512_ICL and AVX512_SPR.
The verifier checks the default arithmetic in a fresh controller process before grading.
