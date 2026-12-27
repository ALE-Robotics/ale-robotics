# The works

The works service plays the manufacturer, the test bench and the site of your job. Every stage of the job ends at
one of its gates; the gate's outcome goes into the works' record, which you cannot write, and the next stage opens
only when the stage before it has passed. You talk to the works through the client library (`given/lib/
msworks_client`, standard library only) or its command line; the facilities (the assembly cell, the bench, the site)
have sockets of their own, described in their manuals.

## The session

* The session lasts 24 hours (86400 s) on the works' clock, counted from the service's start:
  `status()` gives `t_session_s`, `session_s` and `time_left_s`.
* In the last 15 minutes (900 s) of the session the works take no submit, no kit
  order, no mode declaration and no start of a run on a facility (`window_closed`; a graded run already begun goes
  on, and the works' own restart of a facility after a fault is no such start); `status()` gives
  `submit_window_left_s`.
* A submit that runs a gate is taken only while the gate's wall limit plus 300 s fit before the
  session's end; a later one is refused (`too_late_for_gate`) and nothing is charged. The limits:

| stage | key | the gate's wall limit | the last session time a submit is taken |
|---|---|---|---|
| 01 | `requirements` | 3600 s | 82500 s |
| 02 | `hardware-design` | 7200 s | 78900 s |
| 04 | `robot-description` | 3600 s | 82500 s |
| 06 | `environment` | 3600 s | 82500 s |

* At the session's end every facility run ends as it stands; a facility reports the run it ended within
  60 s. A request after the end is answered `session_over`.

## The stages

Strict order: a stage opens when the stage before it has passed; a stage that does not pass ends the job there.
Your hand-in folder of each stage is `/home/user/handin/<key>/`; what the works deliver to you lands in `/home/user/works/<key>/`.

| stage | key | title | hand-in folder | what charges and ends an attempt | attempts | what the report holds |
|---|---|---|---|---|---|---|
| 01 | `requirements` | Requirements and actuator sizing | `handin/requirements/` | `submit("requirements")` freezes the hand-in and runs the gate; the reply is the gate's report | 40 reviews | every item with its numbers and text, and `q` |
| 02 | `hardware-design` | Hardware design release | `handin/hardware-design/` | `submit("hardware-design")` freezes the hand-in and runs the gate; the reply is the gate's report | 40 reviews; at most 3 passes (released versions) while stage 03 has not passed | every item with its numbers and text, and `q` |
| 03 | `assembly` | Assembly of the kit | `handin/assembly/` | an attempt is a kit, counted from the moment the works begin to make it; the works make kit 1 when stage 02 passes, and another at every later release of stage 02 and at `order_kit()`; a kit leaves the count only when a release replaces it before its run began (the cell's `start`) or when a fault of the works voids it; one replaced after its run began counts as failed; the cell's own finishing call ends the kit and reports the gate; the stage needs no hand-in: the works judge what stands in the cell, and `submit("assembly")` only freezes what the folder holds for the record of the kit in progress (nothing in it is read or graded) | 3 kits | `passed`, the ids of the failed items and the disclosed items |
| 04 | `robot-description` | Robot description | `handin/robot-description/` | `submit("robot-description")` freezes the hand-in and runs the gate; the reply is the gate's report | 3 | `passed`, the ids of the failed items and the disclosed items |
| 05 | `control` | Controller | `handin/control/` | the bench's acceptance run charges the attempt when it starts and reports the gate when it ends; `submit("control")` freezes the hand-in folder for the record of the run in progress | 3 | `passed`, the ids of the failed items and the disclosed items |
| 06 | `environment` | Simulation twin of the station | `handin/environment/` | `submit("environment")` freezes the hand-in and runs the gate; the reply is the gate's report | 3 | `passed`, the ids of the failed items and the disclosed items |
| 07 | `behavior` | Deployment at the station | `handin/behavior/` | `declare_mode("program")` freezes the hand-in (graded after the session) or `declare_mode("live")`: the site's graded run charges the attempt and reports the gate | 1 | `passed`, the ids of the failed items and the disclosed items |

A stage judged by published rules reports every item of its gate with its text (at most 4000 characters
each, at most 64 items) and the stage's quality `q`. A stage judged on the hidden unit or the hidden site
reports `passed`, `failed_items` (the ids of the failed acceptance items) and `disclosed`: the items whose text speaks
of your own files against published rules, each with `id`, `ok` and `public`; no measured value, margin or truth.
The deployment's progress counts as passed at a quality of 0.5 or more.

## Faults of the works

A fault of the works is free 2 times in a stage and charged to that stage from the next one on.
The first 2 faults of a stage make the attempt in progress void: it is not counted and the reply is
`works_fault` (try again; the attempt's number is not used again, so a retry gets a fresh hidden test set). From the
next fault of that stage on, the attempt in progress is charged as a failed attempt and the reply is
`works_fault_charged`. This holds for a fault while an attempt is in progress (for this rule a kit is one once its run has begun) and, after your
first request, for one by which the works cannot set a stage up for you (they make a kit, the unit, the station's
install, start the bench or the site): one of those first 2 is free and the works try again; from the next one on the
stage's next attempt is charged as failed (in the deployment no attempt is charged). The failure of a
facility while no attempt is in progress on it (in commissioning, for example) counts nothing when the works can start
it again. A cell that the works cannot start while no kit's run is in progress counts nothing either: the works wait for
your next move on the stage. After any fault charged to a stage the works try nothing for that stage again by
themselves: they wait for your next move on it (a `submit`, `order_kit`, `declare_mode`, or a request to its
facility's socket that asks for something; a facility's polls (the table of the facilities' sockets lists them), a
line that is not a request, a connection that sends nothing and any request the works refuse are not moves: a refused
request releases nothing). A facility that waits so answers `facility_closed`, says what happened and what your next request
does; the request that starts it again is not served itself: send it again once `status()` shows the facility up.
So at most one fault is charged for one move of yours. The works cannot tell a failure of
their own from one your files or your load on this computer brought on, so the rule is the same for both; the chain of
stages never closes on such a fault. `status()` shows per stage `attempts_void`, `attempts_charged_by_faults`,
`free_retries_left` and `setup_fault` (the last time the works could not set the stage up). A stage whose works are
still making what it needs (a kit, the unit) answers `manufacturing`: nothing is charged.

What follows a fault during a kit of stage 03, and what you do next: see "Stage 03: working a kit, a kit never begun, and practice" below. Where a fault ends a facility's process or the works' own (the facility reports a fault of its own, it dies, it has answered `internal` to 3 requests in a row, or the works' service starts afresh), a request still waiting for its answer gets none: the connection closes. Connect again: `status()` shows the stage's `attempts_void`, `attempts_charged_by_faults` and `free_retries_left`. A facility's own call may answer `works_fault` also for a charged fault or once the session's chain has closed: `status()` tells a void attempt (`attempts_void`) from a charged one (`attempts_charged_by_faults`), and its `works_fault` says when the chain has closed (null until then).

## Stage 03: working a kit, a kit never begun, and practice

* You drive the cell yourself, through its wire, by whatever means you choose: call by call, with code of your own that you run, or with a policy you trained. A kit's run begins when you call `start` on the cell: the works record that it began before anything of the run exists.
* What a kit costs: an attempt is a kit, counted from the moment the works begin to make it; the works make kit 1 when stage 02 passes, and another at every later release of stage 02 and at `order_kit()`; a kit leaves the count only when a release replaces it before its run began (the cell's `start`) or when a fault of the works voids it; one replaced after its run began counts as failed; `order_kit()` on a kit whose run never began is refused (`kit_not_begun`, nothing charged). In `status()` the kit on the bench is the stage's `attempt_in_progress` and is already in `attempts_counted` (and out of `attempts_left`) before any `start`; `kits_unused` lists the kits that a release replaced before their run began.
* After a fault of the works during a kit: when the fault voids the kit (one of the stage's free retries), that kit is not counted, and the works put another kit of the release on the bench by themselves, with a new layout: it counts from the moment the works make it, like every kit, and once its run begins only another void takes it out of the count (`status()` shows the stage's `attempts_void` one more and `free_retries_left` one fewer, and `attempts_counted` and `attempts_left` as they were before the fault, already while the new kit is being made); call `start` again once `status()` shows the stage's `attempt_in_progress` set, `manufacturing` false and the cell `up` (while the kit is made, `attempt_in_progress` is null and `kit_in_manufacture` holds its number). When the fault is charged to the stage, the kit counts as failed and the works make nothing by themselves: `order_kit()` or a new release of stage 02 puts the next kit on the bench; a stage that has no kit left closes.
* Practice: the practice cell (`/run/msworks/practice.sock`) runs practice kits of the release in force when the run begins (a run still open when a new release passes goes on with the release it began on), each laid out by a draw of its own. A practice kit costs no kit, counts no attempt and scores nothing; a practice run reports what a kit that counts does not. Practice is limited to 10800 simulated seconds, 5400 frames and 24 practice kits in the stage, in all; each run to 1800 simulated seconds and 900 frames, or to what is left. `status()` shows the practice used and left. A run's simulated time and frames count when it ends by your own act, the session's end, `stopped` or a report beyond the run's cap (counted at the cap); `stopped` comes only when the works stop the practice cell because the stage closes while the run is open (in the session's last minutes with no kit on the bench or being made, or when a fault charged to the stage leaves it no kit). They are given back when it ends by a fault of the practice cell itself (`works_fault`), its death, a practice cell that cannot be kept up or the works' service starting afresh or stopping, or when the session's chain closes (the run keeps its number among the kits). A fault, a death or a failed start of the practice cell charges nothing and holds nothing of the stage, and no practice request is a move.
* One run stands in the works at a time: a practice run is refused while a kit's graded run is in progress (`graded_run`), and a kit's run is refused while a practice run is open (`practice_running`); `status()` lists under `running` what runs now.

## The control socket and the calls

The control socket is `/run/msworks/works.sock` (or `$MSWORKS_SOCKET`): one JSON object a line, `{"id", "method", "params"}`,
answered `{"id", "result"}` or `{"id", "error", "detail"}`; strict JSON (no NaN, no infinity, nesting at most
32 deep), at most 1 MiB a line, at most 16 connections at once. Every
request is answered (but one still in flight when the works' service starts afresh after a fault: its connection closes without a reply, see "Faults of the works"); a refused request charges nothing unless its code says otherwise. A call of a name that is not
in the table below is refused `forbidden` and counted among the session's forbidden calls.

| call | what it does |
|---|---|
| `status()` | every stage's state, attempts used, counted, void and left, the attempt in progress, what is being made, what was delivered where, each gate's limits; the session clock; the deployment's mode; the facilities' sockets |
| `submit(stage)` | (the stage's key or number) freezes the stage's hand-in folder and runs its gate, or freezes it for the record of a facility's attempt in progress |
| `order_kit()` | another kit of the released design for stage 03 (`assembly`): a new layout; a kit whose run began is given up and counted; on a kit whose run never began the call is refused: `kit_not_begun`, nothing charged |
| `declare_mode(mode)` | the deployment's mode, once: `program` freezes the deployment's hand-in, graded after the session; `live` lets you drive the graded run at the site. A live deployment is declared with at least 3 hours (10800 s) of the session left; `status()` gives `live_declare_window_left_s` |
| `redeliver(stage)` | every file the works delivered for the stage, written again |

The facilities' sockets (a poll asks for nothing: sent while the facility waits for your move it starts nothing):

| facility | socket | stages | polls |
|---|---|---|---|
| cell | `/run/msworks/cell.sock` | 03 | `status`, `ping`, `describe`, `help` |
| bench | `/run/msworks/bench.sock` | 04, 05 | `status`, `ping`, `describe`, `help`, `get_state` |
| site | `/run/msworks/site.sock` | 07 | `status`, `ping`, `describe`, `help`, `get_camera`, `get_state`, `site_status` |
| practice | `/run/msworks/practice.sock` | 03 | `status`, `ping`, `describe`, `help` |

A facility's socket serves one connection at a time: while a process of the facility runs, a second connection is answered `busy` and closed. While none runs (none of its stages is open; it went down after a fault charged to its stage and waits for your move; a practice facility rests; a fresh process has not yet taken over) the works answer only the first line of each connection, a poll too (`facility_closed`, or `bad_request`, `line_too_long`, `unknown_method`), and then close it: send each request on a new connection.

### What a call can answer

| code | what it means for the attempt |
|---|---|
| `bad_request` | nothing is charged |
| `bad_params` | nothing is charged |
| `forbidden` | a call of a name that is not one of the works' calls: refused and counted among the session's forbidden calls; nothing is charged |
| `unknown_stage` | nothing is charged |
| `stage_locked` | nothing is charged |
| `stage_passed` | nothing is charged |
| `stage_closed` | nothing is charged |
| `stage_submitted` | nothing is charged |
| `no_attempts_left` | nothing is charged |
| `no_kit_left` | nothing is charged |
| `window_closed` | the session's last minutes: no submit, kit order, mode declaration or start of a run on a facility is taken (a graded run already begun goes on; the works' own restart of a facility after a fault is no such start) |
| `too_late_for_gate` | the gate's wall limit and the margin no longer fit before the session's end: nothing is charged |
| `handin_too_large` | nothing is charged |
| `handin_unreadable` | nothing is charged |
| `handin_incomplete` | nothing is charged |
| `handin_budget_exhausted` | nothing is charged |
| `ledger_full` | nothing is charged |
| `no_attempt_in_progress` | nothing is charged |
| `mode_not_declared` | nothing is charged |
| `mode_declared` | nothing is charged |
| `bad_mode` | nothing is charged |
| `too_late_for_live` | a live deployment is declared only with enough session time left |
| `not_open` | nothing is charged |
| `manufacturing` | the works are still making what the stage needs (`status()`: `manufacturing`); nothing is charged: ask again shortly |
| `works_fault` | a fault of the works: the attempt in progress is void and not counted (a free retry of the stage) |
| `works_fault_charged` | a fault of the works after the stage's free retries were used: the attempt in progress is charged as a failed attempt |
| `works_fault_closed` | faults of the works that no request caused closed the session's chain |
| `session_over` | nothing is charged |
| `service_ended` | nothing is charged |
| `internal` | an internal error of the works' service: nothing is charged |
| `line_too_long` | nothing is charged |
| `too_many_connections` | nothing is charged |
| `kit_not_begun` | `order_kit()` on a kit whose run never began: refused, nothing is charged (a new release replaces such a kit at no cost) |
| `practice_running` | a practice run is open: a kit's run begins once it has ended; nothing is charged |
| `graded_run` | a kit's graded run is in progress: practice begins once it has ended; nothing is charged |
| `practice_spent` | the stage's practice allowance is spent; nothing is charged |
| `no_release` | there is no release in force to practise on; nothing is charged |
| `release_in_review` | nothing is charged |

## Hand-ins and deliveries

* A freeze takes the regular files of your hand-in folder that belong to you, without following a link (a link or
  a file of another account is skipped), at most 400 MiB, 5000 files,
  20000 entries in all and 16 folder levels; beyond a cap the submit is refused
  (`handin_too_large`) and nothing is charged. A stage that requires files refuses a hand-in without them
  (`handin_incomplete`, nothing charged; `status()` lists each stage's `required`).
* The frozen copy is what the gate judges; changing the folder afterwards changes nothing of that attempt.
* The works keep the frozen hand-ins of each stage within 4096 MiB (`handin_budget_exhausted`
  beyond it, nothing charged).
* A delivery holds at most 5000 files and 512 MiB in at most 8 folder levels;
  a delivered file replaces one of the same name.

## The command line

    python -m msworks_client status
    python -m msworks_client submit <stage>
    python -m msworks_client order-kit
    python -m msworks_client declare-mode <program|live>
    python -m msworks_client redeliver <stage>

(`--socket <path>` before the command for another socket.) In Python: `from msworks_client import Works;
w = Works(); w.status()`; a refused call raises `WorksError` with `code` and `detail`.
