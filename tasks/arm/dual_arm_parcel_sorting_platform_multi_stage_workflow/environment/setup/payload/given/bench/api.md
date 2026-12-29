# bench.sock

One JSON object per line, `{"id", "method", "params"}` -> `{"id", "result"}` or `{"id", "error", "detail"}`; strict JSON (no NaN, no infinity); unknown parameters are refused. The client `lib/msplant_client/` wraps it (`BenchClient(path)`, `call(method, params)`).

| method | params | result |
|---|---|---|
| `describe` | none | the stand, the tick, the arms (joints, tool site, end effector), the links, every joint (module, link, range, peak and rated torque, no-load speed, each frame field as `[lo, hi, bits]`, envelope, protection), the drive law, the tracker, the check weight, the torque-figure noise, the budgets |
| `get_state` | none | `t_s`, `joints.<joint>` {`pos`, `vel`, `tau`, `status`: on, off or tripped}, `weights`, `grip`, `stage`, `budget_used` {`bench_s`, `tracker_readings`, `calls`} |
| `step` | `frames` {joint: {`p`, `v`, `kp`, `kd`, `t`}} (finite numbers, any subset of the fields; a joint left out keeps its last frame), `n` an integer of at least one and at most 50, `grip` {arm: a number from `0` (open) to `1` (closed)} (optional) | the state after the ticks, `events` [{`kind`, `t_s`, `joints`}] when any, `job` during an acceptance run |
| `measure_tool` | `arm` (`left` or `right`) | `arm`, `t_s`, `pos` [x, y, z], `quat` [w, x, y, z] of the tool site in R; not during an acceptance run |
| `attach_weight` | `arm`, `on` (true or false) | `arm`, `on`; counts 5 s; not during an acceptance run |
| `home` | none | the state; counts 10 s; not during an acceptance run |
| `acceptance_start` | none | `jobs` (the count), `attempt` (control stage only; charges an attempt) |
| `next_job` | none | a job {`job`, `kind` reach or line, `arm`, `weight`, `target` or `start` and `end` {`pos`, `quat`}, `speed_m_s`, `tol` {`pos_m`, `ang_deg`}, `hold_s`, `time_limit_s`, `remaining`}, or {`job`: null} when every job was served |
| `job_report` | `job` (the active job's id), `decline` (true or false) | `job`, `recorded` |
| `acceptance_finish` | none | `passed`, `failed_items` |

Error codes: `bad_params` (a parameter of the wrong type, out of range or unknown), `forbidden` (an unknown method, or a call not allowed now), `budget_exhausted`, `job_active` (report the current job first), `manufacturing` (the works are still making the robot or drawing the acceptance jobs: try again), `works_fault` (a fault of the works: the attempt in progress is void and not counted), and the works' own refusals of a charge (`no_attempts_left`, `not_open`, `session_over`).

Budgets per stage (simulated bench time, tracker readings, calls): see `manual.md`; the world advances only in `step`.

