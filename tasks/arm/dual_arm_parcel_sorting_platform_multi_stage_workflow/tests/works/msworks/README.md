# msworks: the works service of a multi-stage workflow task

The works service runs inside the agent's sandbox for the whole session. It plays the manufacturer, the test bench
and the site: each stage of the workflow ends at one of its gates. A gate judges the stage, the outcome goes into a
ledger the agent cannot write, and the next stage opens. After the session the verifier authenticates the ledger,
re-computes what can be re-computed, grades the deployment and writes one reward plus a progress record (how far the
agent got, unaided).

Standard library only (the service starts before any heavy package loads). Python 3.10 or later; Linux (seccomp,
prctl).

Three properties hold throughout:

* **No sequence of the agent's actions ends in an error of the task; a fault of the works is free twice in a stage,
  then charged to it, and the verdict says whether the episode was clean (`episode_clean`).** A fault met while an attempt or a kit that follows the agent's request or hand-in is in progress (a gate that
  raises, returns an invalid result or passes its wall limit, an exception while a result is checked, kept or
  delivered, a worker or a facility that dies during it, three failed facility requests in a row) makes that attempt
  void and uncounted the first two times in a stage (`works_fault`; a void kit is replaced by a new kit, charged like every other kit); from the third
  on the attempt is charged as failed (`works_fault_charged`). A raising plugin or a dead facility with nothing in
  progress counts for nothing; a worker or a facility that dies after it served a request is restarted without limit.
  Once the session has begun (the ledger's `session_begun` line, at the agent's first request), a hook that fails
  and a facility that cannot be kept in service are faults of the stage they open or serve: free twice, then the
  stage's next attempt is charged (the deployment: no attempt); they never close the chain. **At most one charge for
  one move of the agent:** after ANY charged fault of a stage the works hold what serves it (its facilities, the hold
  kept on disk and kept across a restart; its `on_open`) and try nothing again until the agent's next move (a submit,
  a kit order, the mode, a facility's charge, a request to a held facility that is not one of its polls); a bare
  connection, a poll (the defaults and a facility's `FACILITY["polls"]`, printed in the manual) and a request the works
  refuse are no move (every refusal is decided before anything is released), and a held facility's answer says what
  happened and what the next request does. A facility's socket answers every line while no process of it runs, down
  or held (a line the strict reader refuses `bad_request`, an oversized one `line_too_long`); no line ends the thread
  that answers it. A start whose process cannot be spawned is a failed start, tried again through the death path. What happens before the first request (a hook or a facility that fails at the
  boot, workers that die before they serve anything, a boot or its self-test that fails) closes the chain, and the
  verifier reports an error of the task (reward 0, exit 3), never a zero score. A re-computation's child gets ten times
  the session's address space or the verifier's own hard limit when that is smaller (`verifier_address_space` at the
  verifier's start when the hard limit is below the configuration's child ceiling; the metrics say which was used). The verdict's `episode_clean` is false
  when any fault was charged (`works_faults_charged` > 0) or the verdict carries an error of the task: such an episode
  should be run again before its reward is reported. No setup step or probe may send a line on a works socket before
  the agent starts (the first line begins the session). INTERFACE.md section 3 has every rule.
* **Every child is declared and tried before the session; its end is decided by protocol, never by text.** Every
  gate and facility declares the programs its parser children run, the modules they import and the works files they
  open; at every service start, before the service reports ready, the works start each declared entry once as the
  parser account (the boot self-test), and a failure fails the start (the setup fails, no agent spends a session on a
  works that cannot judge). Each child runs through the works' prelude, which imports the declared modules and opens
  the declared files before it sets its mark on the launcher's status pipe: an end before the mark is the works'
  (`works`, `unprepared:<what>`), an end after it follows the gate's published limits (CPU seconds, address space,
  output size; a child that ends by a limit or its own crash is run once more, `limit` named twice: the gate's
  contract finding). Nothing a child prints decides anything. A child's data are the works' files: a package's or a
  configured asset folder's (`{"asset": key, "path": rel}`), never the hidden folder (hidden values reach a child by
  stdin only). The walk before the mark opens every file below every declared folder, links followed and their
  targets opened. After the mark the prelude watches the entry's own Python opens (an aid: logged, deciding nothing)
  and names the cause of its end: when the exception that ended it is a failed open of a works path or an import, the
  crash is the works' (`undeclared:<kind>`), never the hand-in's; probes a library made and handled decide nothing.
  The watch cannot see native code (a simulator's loader, a CAD kernel) or processes the entry starts: an entry that
  gives works files to a native loader loads every one of them in its self-test mode (`msworks_prelude.loading`), so
  that the boot self-test proves them. Each entry's self-test runs under its declared limits (`child_limits`, required
  in the real regime) and the children's environment. A fault inside an attempt, whatever its class, is void twice
  per stage, then charged; only faults before the session's first request close the chain.
* **A charged fault of the live deployment costs a shift, never the deployment.** Its fault line is charged, no
  failed gate line is written, the facility is told and seals the shift as it stood; the run goes on.
* **No request of the agent can end a facility or the service, or be taken as a result.** Both wires parse strict
  JSON (no non-finite number however written, no integer of 2**63 or more, nesting at most 32 deep, 1 MiB lines),
  answer every request, and build replies with finite numbers only. Facility plugins validate every parameter and
  answer error codes (`msworks.testing.fuzz_facility` checks it); a value the agent sends is never a gate result.
* **Nothing non-finite ever scores.** Every q (a gate's, a facility's, a re-computation's, the deployment grader's)
  must be a finite number in [0, 1]; anything else is a fault in the session and an error of the task in the
  verifier.
* **Agent files are read by parser children only, and children write only in their job folder.** The gate-side copy
  of a hand-in, its archive and the agent's live folders cannot be opened by the service account (the real regime:
  file ownership; both regimes: an audit hook); gates load the result files of their confined children and check
  them; the result folders are removed after each gate; a child's writes are confined to its job folder (Landlock);
  the verifier's children run as the parser account; no child can make a System V or POSIX IPC object.
* **The verifier locks before it reads.** In the real regime `evaluate` runs as root and first makes the restored
  record, the hidden folder, the key file and the installed packages root's with no access for any other account
  (the packages keep the parser account's read entry); every folder it makes is its own; other accounts get data only
  by copy into a folder prepared for one process (`vctx.private_dir`); `vctx.locked_paths()` lists what a plugin must
  find closed to the account it starts.

## Pieces

| module | what it does |
|---|---|
| `canon` | canonical JSON (the bytes a MAC is taken over); the strict, depth-capped loader; finite replies |
| `keys` | the task secret (64 hex characters) and the keys derived from it (`ledger`, `seal`) |
| `ledger` | the ledger: an HMAC-SHA256 chain, one canonical JSON line per event; writer (append + fsync) and authenticating reader |
| `draw` | keyed draws `draw(secret, purpose, counters, n)` (BLAKE2b under the secret, linear in n) and a `Drawer` (uniform, integer, choice, shuffled, normal) |
| `store` | atomic files, sealed files (JSON with a MAC under the seal key), append-only logs |
| `harden` | seccomp filters (AF_UNIX only; no socket at all), capability trim, privilege drop, the read guard (an audit hook), Landlock write confinement |
| `chan` | the framed messages between the service's own processes |
| `freeze` | the snapshot of a hand-in folder (no link followed anywhere, the agent's own regular files, caps), its digest, the archive of a snapshot |
| `machine` | the stage table, the rules of every event (faults, void attempts, retention, the line that records a kit's run, kits never begun, practice runs and their allowance), the state replayed from the ledger (the service and the verifier use the same code) |
| `gates` | the plugin interface: `GateContext`, loading and checking a plugin's result, what the agent learns of a gate, the loaders of a child's results, archives of works-made files; what a child's end means (`classify_child`); the declared children (entries, imports, works files, wall), the match of a call to its entry, the prelude's argv, the boot self-test's argv and the check that a gate's wall limit covers two runs and the works' margin |
| `childrun` | the confined parser child (no hidden data, no socket, resource limits); its launcher's status pipe (did it start the program? did the prelude set its mark?) and the child's own resource usage |
| `prelude` | the first program of every declared child (standard library only): the entry's program checked, the declared imports and works files opened, the mark "prepared", then the entry as `__main__`; the files offered to the entry as `msworks_prelude`; after the mark an audit hook that reports the entry's failed opens and imports of undeclared works paths on the status pipe |
| `numeric` | the numeric pins every works process and child runs with (the BLAS kernel, the array library's dispatch below AVX-512, one thread per pool, OpenCV's pool included, two allocator arenas) and the array library's run-time report |
| `config` | the configuration file `ms-works-config/1` |
| `make_config` | writes the task's configuration from the table of module names (placeholders for what is not built) |
| `supervisor` | the root process (a child subreaper): sockets, worker restarts (paced; unlimited once a worker served a request), freezes and archives, restores, deliveries in batches, parser children, the cache's removal, the end note |
| `worker` | the service account's process: the control wire, gates on their own threads under a wall limit, hook jobs, faults, the ledger, the record, deliveries and their retries, facilities |
| `facility_host` | facilities (cell, bench, site, the practice cell) in their own processes, each on its own socket, holding no task secret; a practice facility's reports pass the works' filter of what practice may tell |
| `service`, `run_service.py` | the entry point: `python -I -B msworks/run_service.py` (as root, from the task's setup) with the configuration's path in `MSWORKS_CONFIG` and the episode's id in `ALE_EPISODE_ID`, so that the command line, which every account can read, holds neither; `--config` and `--episode-id` for tests and a development start |
| `verify` | the verifier's side: `evaluate(...)` (the lock first), `write_result(...)`, `exit_code(...)`; `python -m msworks.verify` |
| `lockdown` | the verifier's lock (`lock_private`, `lock_code` with the parser account's ACL entry), `opens_as` (with the account's full group list), `account_groups`, `private_folder` |
| `manual` | the works' manual for the agent (`given/works/manual.md`) printed from the stage table and the constants: `python -m msworks.manual <dir> --config works.json [--strict]`; a facility's poll is printed only when the facility declares it printable (`FACILITY["printable_polls"]`); a facility module it cannot import is named on stderr (with `--strict`: exit 2, no manual) |
| `polls` | the works' side of the facilities' polls (`WORKS_SIDE_POLLS`, one constant) and the integration build's report of a configuration's polls: `python -m msworks.polls <works.json>` (JSON; exit 0 when no poll is undeclared, no request of the works' side is printable and every facility module imports) |
| `client/` | the agent's client library (ships as `given/lib/msworks_client`): `Works`, a CLI, the socket helper |
| `dummy_plugins/` | seven dummy gates, a dummy facility (its `begin` calls `fctx.run_begin`) and a dummy practice facility (`practice.py`: practice runs through `fctx.practice_begin` / `practice_end`) in the pattern every plugin follows (agent files parsed in a child; every facility parameter validated) |
| `testing/fuzz_facility.py` | the request fuzzer other packages' tests call on their facilities (`fuzz_socket`, `fuzz_handler`) |
| `testing/harness.py` | the works' test harness as an importable module (`Service`, `dummy_table`, `evaluate_dev`, `wait_for`), which stops its services at exit and on SIGTERM / SIGHUP however it was loaded (INTERFACE section 20) |

## Stage 03: a kit's run, kits never begun, and practice

At stage 03 the engineer drives the graded cell itself, by whatever means it chooses; the works run no assembly
program of the engineer and serve no other way of working a kit (`run_program` and `stop_program` are no methods of
the works: answered `forbidden` and counted, as any other name). The task's table (`make_config.STAGES`) names at
stage 03 `modes ["live"]` (the table's key for "this stage records each kit's run") and `practice`, and the
configuration names the practice facility (`practice: true`). Then the kit's `mode` line `{mode: live, by: start}` is
written by the works when the graded cell calls `fctx.run_begin` on the engineer's `start`, before anything of the
kit's run exists; a judged kit needs it; a kit never begun is not counted when a new release replaces it
(`kit_replaced` with `unused`) and `order_kit` on it is refused (`kit_not_begun`); practice runs of the release in force
are `practice` lines checked against the printed allowance (10,800 simulated seconds, 5,400 frames, 24 practice kits)
on write and on replay; a practice facility's faults, deaths and failed starts count nothing, take or release no hold
and never become a fault of the stage; one run stands in the works at a time. A kit a release under its gate will
replace begins no run meanwhile (`release_in_review`, uncharged); a practice facility has its own state folder and kit
cache (siblings of the graded cell's), so a practice start, run and death leaves the graded cell's folders byte for
byte; it draws only its stage's practice purpose; a report leaves it by two replies only, `inspect` and `finish`,
which pass the works' filter of what practice may tell (other keys, values of a wrong kind and texts of a wrong form
stripped and logged; a list loses only its wrong entries and what lies beyond its first 64), and from the top level of
every other reply of a practice facility the keys of a report are stripped and logged (a graded facility's replies
are never filtered); a practice facility ends its runs by the engineer's ends or `works_fault` (refunded), never by
the works' own ends or `over_cap` (refused); a refunded run gives back its time and frames, never its place among the
practice kits; an open practice run ends refunded when the service is stopped, ends for good or its chain closes; a
practice end beyond the run's cap is recorded at the cap (`over_cap`) and the run closed; a graded
facility that gives up while the kit on the bench never began charges nothing and voids nothing (counted per stage:
more than two at one stage is not clean). A stage that names none of this behaves as before; `make_config
--stage03-plain` writes stage 03 so (the table the reference chain's kept ledger was written under), and
`make_config --practice-sim-s / --practice-frames` set the practice allowance's two numbers (each at least one run's
cap; the kits' count and a run's cap stay the table's). For the integration build, `python -m msworks.polls
<works.json>` reports every poll of a facility that is neither declared printable nor of the works' side
(`polls.WORKS_SIDE_POLLS`) and every facility module that does not import (exit 0 when nothing is listed); the
manual's generator names on stderr each facility module it could not import, and with `--strict` writes no manual
(exit 2), as `make_config --strict` exits 2 on an import problem. INTERFACE.md
section 21 is the practice facility's contract, with the operations, the `status()` fields and the verdict's fields.
The review's level is withdrawn: nothing declares one, and the works decide and pass none.

The verifier re-computes, per stage, only the gate line the chain rests on (the stage's last pass; the deployment's
last gate line): failed lines and replaced passes are authenticated, digested and replayed.

## Two regimes

* **real**: started as root by the task's setup; three accounts (the service's, the agent's, the parser children's);
  the supervisor keeps CHOWN, DAC_OVERRIDE, KILL, SETGID and SETUID; the worker drops to the service account before it
  imports a plugin. `tests/root/run_root_checks.sh` checks it as root in the task image.
* **development** (`--dev-root DIR`, any account): the same processes and files under `DIR`; the account changes and
  the capability trim are skipped and listed in the ledger's first event (`detail.skipped`). The seccomp filters and
  the read guard are installed in both regimes (`"handin_access": "shared"` lifts the guard in this regime only, for
  plugins still reading hand-ins in the worker). The verifier refuses a ledger of another regime than the one it is
  told to expect. The strict switch `MSWORKS_DEV_STRICT=1` (a test run's environment) makes this regime's leniencies
  about declarations the real regime's failures (INTERFACE.md section 19).

## Files

State folder (an artifact of the task; the service account's, 0700): `ledger.jsonl`, `record.json` (sealed summary:
the last line's number and MAC and the one before, the stages, the forbidden-call count, the episode),
`state.json` (the session clock's anchor), `snapshots/<digest>.tar` (the frozen hand-ins the record keeps, once per
distinct content; root's in the real regime), `acceptance/<stage>/<attempt>.json` (sealed private results of the
gates), `state/<stage>/` (the plugins' own files; `deliveries.json` and `deliveries/<n>.tar`, every delivery;
`hooks.json`), `service.log`, `supervisor.log`, `requests.jsonl`. Outside the record: `snap_work/handin/` (the
gate-side copies, the parser account's) and `snap_work/results/` (the children's result files, the service
account's, removed after each gate), `snap_work/cache/` (the works' cache, `ctx.cache_dir`: the service account's,
0700, removed when the service ends), the service's copy of the hidden data (`hidden_copy`), the children's job
folders (`child_root`). When the service ends for good and no worker could write the closing lines, the supervisor's
note `service_ended.json` (INTERFACE.md section 12). The as-built unit: `asbuilt/<n>.tar` and its sealed pointer `asbuilt/current.json`
(INTERFACE.md section 10).

## Tests

    cd pkg/msworks
    PYTHONDONTWRITEBYTECODE=1 OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 MSWORKS_TEST_TMP=<a short folder> \
        python -B -m pytest -q -p no:cacheprovider --basetemp=<a folder> tests

`MSWORKS_TEST_TMP` must be short: a Unix socket path is at most 107 bytes. The tests run the service in the
development regime on the dummy plugins and on the probe plugins in `tests/plugins/` (each test starts its own
service as a new process group and stops that group). What needs root is `tests/root/run_root_checks.sh` (as root
in the task image; `--dev` runs the checks that need none).

| file | what it tests |
|---|---|
| `test_ledger.py` | canonical lines; a changed, dropped, reordered, inserted or cut line; a foreign key; non-canonical spacing; the clock; the writer's repair of an unfinished line; links |
| `test_draw.py` | determinism and separation of the draws; the helpers' ranges and balance |
| `test_freeze.py` | copy and digest; links, fifos, `__pycache__`; a hand-in folder replaced by a link; a sub-folder swapped for a link during the copy (a racing thread); every cap; a second freeze; files of another owner (root only) |
| `test_machine.py` | the rules: order, attempts, kits and releases, record submits, the mode, the table |
| `test_service.py` | the service end to end: all stages in both modes; stop at a stage; locked stages; forbidden calls; published and hidden feedback; attempts running out; kits and releases; the mode once (and only with its required files); the window; a worker dying mid-gate (void); a gate that raises (void); links in a hand-in; facility sockets (closed, busy, a death: void); JSON-only requests and the line cap; one archive per hand-in and a stage's budget; status while a gate runs, gates in a queue; a delivery into a link; a facility reaching the release and sealing files; no hidden value in any reply of a whole chain |
| `test_faults.py` | a bench death then a pass counts in full; a gate raising on a review never voids the chain; a cell death during a kit voids it and a new kit comes (on the plain table; on the task's once the kit's run has begun, and a death before the start counts nothing); a kit hook that fails voids the kit (both tables); NaN never ends a facility or the service; a deep line is a bad request everywhere; three internal errors in a row; a kit hook that fails; a hook that always fails at the boot, before any request, closes the chain (task error); a gate past its wall limit; an invalid gate result |
| `test_retention.py` | old failures dropped, the verifier following; the review cap; a dropped archive shared with a kept one; budgets per stage |
| `test_boundary.py` | a gate cannot read the hand-in or list the archives in the worker; in-process reads when the development configuration asks for them; the gate-side copy; a facility holds no secret, is not dumpable, draws through the worker; the works' own files cannot be sealed by a facility; kit files made in a child reach the record and the agent |
| `test_hooks.py` | a slow kit does not block status; a kit hook past its wall limit; on_open as a job; the first stage's on_open at the first start |
| `test_details.py` | the deployment's pass mark; the record lagging or leading by a line; the episode binding; linear draws; the delivery writer's descriptors and wall limit; required files; redeliver; the session's end; the busy race; the q tolerance |
| `test_fakeroot.py` | the supervisor's privileged steps against a fake-root layer: who would own the gate-side copy, the archives, the children's results, the deliveries |
| `test_make_config.py` | the configuration generator: modules found, placeholders, the loaders |
| `test_verify.py` | score and progress on recorded ledgers; the prefix rule; a changed or missing snapshot; ledger faults; a re-computation that disagrees; a later pass after a failed stage; faults void twice, then charged (the chain stays open); reviews before a pass and a forged pass |
| `test_determinism.py` | two sessions with the same hand-ins write the same ledger apart from the clock, on the plain table and on the task's (the cell's start begins the kit's run) |
| `test_childrun.py` | the child: no socket, the wall limit kills its group, the memory limit, the output cap, the verifier's own child |
| `test_client.py` | the client copied alone as `msworks_client`; its CLI against a running service |
| `test_outcomes_and_lock.py` | a facility that dies on its own after the session began (a fault of its stage, never a closed chain) and one restarted without limit after requests; a facility raising during a hook (nothing counted); the adversary on a submit stage and on a facility stage (no error of the task, at most two void attempts); the child's three outcomes, the second run and the limit's text for CPU, memory, output and a crash; the cache in the session and in the verifier; the verifier's private folders and locked paths; the lock on the caller's own tree (modes, ACL entries); a non-root real-regime verifier stops before it reads; re-computation and deployment metrics in the verdict; the supervisor's note before and after the session's end; numpy results; a gate without its wall limit; no IPC object in a child; a delivery kept from its staged copy; a delivery of more files than one writer batch; the supervisor reaping a parser's orphaned grandchild (a subreaper) |
| `test_manual.py` | the works' manual: no digit in the template, every number bound to its constant, a changed constant changes it, every code explained, nothing of the works' side printed |
| `test_manual_kit_cost_hand_in_faults_sockets_and_practice_ends.py` | the manual's sentences on a stage of kits whose runs are recorded, each bound to its code: what a kit costs (one rule in the stage's row, its section and the row of `order_kit()`; `status()` read at four points of a running service), no hand-in at that stage, what follows a fault during a kit and when a connection closes without a reply, a facility's socket (one connection at a time; only the first line while no process runs), which ends of a practice run count and which give it back; a table whose stage of kits names no modes keeps every one of these texts |
| `test_manual_void_replacement_and_facility_fault_answer.py` | the manual's void bullet: the void kit not counted, its replacement a kit like every other (`status()` read at four points of a running service: before the fault with the kit begun, while the replacement is being made, on the bench, after its start; never out of `attempts_counted`); a facility's own call may answer `works_fault` for a charged fault or a closed chain (`status()` tells them apart), printed only where a stage names `modes`; the row of `order_kit()` with one bracket; a table that names no modes keeps its texts |
| `test_results_faults.py` | non-finite numbers (1e400, huge integers, NaN q from a grader or a re-computation, None from a re-computation); a delivery of a missing file (a fault that releases the attempt); faults only while an attempt is in progress; bad facility params answered `bad_params`; the request fuzzer on the dummy facilities (and that it reports a raising plugin); disclosed items of a hidden stage; the verifier's child (not root in the real regime, results removed); a facility's `close()`; no child result left after a chain; seal paths normalised; a gate limit that does not fit before the session's end; workers that die before they serve (the closing lines); a hand-in that crashes the worker (void twice, then charged); the read guard on the agent's live folders; a child's writes confined to its job folder; a stage that never opened after a pass, opened at the next start; a parser child ended when its gate passes its wall limit (the worker is back within seconds) and when the service stops |
| `test_child_outcomes.py` | a hand-in that ends the worker, sent forty times as the first request of a restarted worker (never service_ended; a scored verdict); a missing script, a kill with little CPU and a SIGTERM are the works'; an undeclared import error stays a crash; a crash and the CPU limit stay limits; the launcher's status pipe (missing, unreadable, started; the program cannot reach it); the boot self-test of declared entries (a missing script and a failing top level fail the service's start before any agent input; a good entry passes once; only the top level runs); a gate's wall limit against two runs and the margin (the numbers in the error; the development note); a hand-in at the session's CPU limit verified without a task error (a failed line, replayed only); a pass whose child met a published limit not re-computed; agreement within 0.02 and not beyond; a pass at the edge follows the ledger; the verifier's wider limits; the numeric pins in the worker and in a child (environment and the array library's dispatch), the report with and without them, make_config and the configuration refusing a changed pin, evaluate setting them; facility starts and deaths, a facility's own fault through `fctx.fault`, its pid in the log, the children's counts in the verdict; a session under another configuration (config_mismatch); a package root holding the record (verifier_layout); the real regime refusing the development switches; `opens_as`' group list; the caller's plugin folders first on the verifier's path and the supervisor's raised open-file limit |
| `test_declared_data.py` | the data forms (the hidden form refused with its reason; the asset form resolved below the configured folder, the configuration's and make_config's `assets`; a service that refuses a plugin with the hidden form; an asset declaration through the session and the verifier's re-computation, also with the folder locked as the verifier locks it and, closed, as the works' fault; the verifier's lock, kinds and layout checks of asset folders; a file below a declared folder read through the prelude); completeness (an undeclared unreadable works file after the mark is the works' after one run; a missing works file and a lazy import are the works', a path outside the works' trees stays the hand-in's crash, a survived failure is ok; the strict switch; declared asset paths are not reported; the classification of the kinds; in the service a `child_undeclared` fault: void twice, then charged, never a closed chain); the strict switch (declaration notes and unmatched or too-small calls refused); a call below the declared limits; the boot self-test under the declared CPU seconds and in the configuration's child environment; the restart context named once and kept across a worker's restart; a test run stopped by its group leaves no service |
| `test_children.py` | the prelude alone (a missing declared import and an unreadable or missing works file end before the mark as the works', one run; a hand-in text naming an import error stays the hand-in's crash, with and without the prelude; a MemoryError after the mark is the address-space limit; the entry runs as `__main__` with its arguments and reads its file through `msworks_prelude`; the prelude's folder is not on the entry's path; the program cannot reach the status pipe; the self-test mode runs the top level only; the classification uses protocol and resource use only); declarations (the real regime's refusal of an undeclared plugin; the wall margin); the service (an entry that cannot get ready fails the start with its reason, twice tried, the ledger and the verdict say so; a works file that becomes unreadable is a fault inside an attempt: void twice, then charged, never an error of the task, the verdict's child counts equal the log's and its per-class fault counts; a child beyond the declared wall is the plugin's fault (void twice, then charged); a charged fault carries its children and the works' reason; an echoed import error is the hand-in's finding; an undeclared child in development runs with a note); the live deployment (faults in three graded shifts then two clean shifts: void, void, charged; no failed gate line; the restart context; a score from the sealed shifts; no task error); stop and start on the same paths three times |

| `test_causes_and_proof.py` | the cause of an end (failed opens a library handles decide nothing: a KeyError after them and the mesh library's material probes stay the hand-in's crash; an open that ended the entry is the cause with its path; a path of the job folder is the hand-in's); the adversary in the service (a hand-in that steers its parser along a path into the works' folder or into an optional import: two voids, then charged, never a task error, the per-class counts in the verdict; a crash after handled probes is a failed gate, no fault); proof before the mark (a closed or dangling link below a declared folder fails before the mark, file named; a readable link is a file of the folder; a missing file below a declared folder is the kind `data`; a Python open of a closed asset file is the works'; a native open is not seen, the self-test of the same entry fails naming the file; an entry that loads its model natively in self-test mode: boot log lines per file, and a closed file fails the service's start with the file named); the prelude's spec off the child's command line; a holder that loads the harness or the conftest by path and gets SIGTERM leaves no service |
| `test_live_run_without_a_gate.py` | a live run that was charged and left no gate line is graded on its sealed shifts, its last attempt void or in progress; one never charged scores nothing; a ledger that does not verify stays an error of the task |
| `test_session_faults.py` | the session's beginning (one `session_begun` line at the first request; a clean episode says so); before it a facility that cannot stay up still closes the chain; after it: a kept release whose `on_kit` raises every time (void, void, charged, no kit by itself, `order_kit` charged again), an `on_open` that raises every time (two free setup faults, then each charged attempt waits for the agent's submit, the stage closes on its attempts), never a task error, never more than two free faults a stage, the replay equal to the live record, `episode_clean` false (also with an error of the task) |
| `test_closed_socket_and_refusals.py` | a facility's socket with no process (down, and held; on a fake runner and on the works' own sockets after a restart with a hold on disk): a line 200,000 deep, NaN, 1e400, bytes that are not UTF-8, objects that are not requests (each `bad_request` with the depth limit), an oversized line (`line_too_long`), the fuzzer's raw lines, each followed by an answered ping; a trickled line cut at the read wait in all; no hostile line releases a hold, a request that asks for something does; a refused submit of the held cell's stage (`no_attempt_in_progress`) releases nothing and charges nothing (the real thresholds, the replay equal); a start that cannot be spawned is a failed start, paced, through the death path; a re-computation's address space under a lowered hard limit (the hard limit, not ten times the session's; the verifier's start refusing a hard limit below the ceiling); the verdict's address-space metrics |
| `test_one_charge_per_move.py` | at the real thresholds (12 failed starts, 5 quiet deaths): a cell that dies on every kit (kits 1 and 2 void, kit 3 charged, then held: an agent that only polls the works and the cell costs nothing, the hold survives a restart of the service, each `order_kit` costs at most one charge); a bench that cannot start (two free give-ups, the third charged and held; bare connections, lines that are not requests and pings start nothing; one request that asks for something starts it again, answered so, and costs one charge); the deployment with a site that dies quietly (charged without an attempt, held, polls cost nothing, the mode is the move, the program graded, the replay equal); counted: between two charged fault lines of a stage lies a move of the agent; never a task error, the replay equal; on the task's table (stage 03 records each kit's run) a cell that never comes up charges nothing (one give-up, held: polls cost nothing, the hold survives a restart, `order_kit` refused `kit_not_begun`, a request that asks for something starts it again) and a cell that goes down after a kit's run began voids that kit and gives up on the next one, never begun, at no charge |
| `test_clean_wall_peak.py` | a verdict with an error of the task is written as not clean; a re-computation whose child takes 2.5 times the session's wall guard (a slower verifier host) ends ok under the scaled guard; a child's peak memory is its own as a program (a starter of 320 MiB, a child killed at a small size is `works killed`; a child killed at 300 MiB is `limit mem_bytes`); the launcher ends as its program ended (exit status, signal, a missing program) |
| `test_modes_rules.py` | the stage table's recorded runs and practice (stage 03 names `live` alone: any other value refused); the replay of a kept ledger of the reference chain on the plain table it was written under (the same state as before; refused on the task's table at the judged kit without its run's line); a kit's run line once, before its run, needed by a judged kit; a kit never begun not counted when a new release replaces it (`unused`), never abandoned; practice lines against the allowance (the next number, the release in force, the run's cap, the sums, refunded ends, one run at a time); a practice end after the chain closed |
| `test_release_review_practice_and_giveups.py` | the last kit not lost to a release's gate (`release_in_review`); a practice facility's own folders (siblings; NEW practice files leave the graded state folder and kit cache byte for byte); practice draws (only the stage's practice purpose; keyed by the open run's release; unlike the graded draw); a give-up with a kit never begun (nothing charged, counted); an over-cap practice end closes the run; `run_program` and `stop_program` answered as any unknown method (forbidden, counted); an open practice run refunded at a service stop and when the chain closes (the closing code); the manual's printable polls; OpenCV's pin and the whole pin values in the log |
| `test_modes_service.py` | through the running works (the dummy cell and practice facility): kits never begun cost nothing, `order_kit` on one is refused uncharged, a report of one is refused, kits begun count as before, the verdict's kits; a judged kit with its run's line; practice runs (limits, sums, `practice_spent`, one run at a time both ways, `inspect`, the end report); a practice facility that dies, reports a fault, ends by a works fault or reports beyond its cap changes nothing of the stage; one that cannot start rests at the real thresholds (no fault line, no closed chain, woken by a request); a worker restart refunds an open practice run and leaves a kit never begun on the bench; at the real thresholds practice is never a move and charges never exceed the agent's moves |
| `test_practice_report_paths_texts_and_ends.py` | a report leaves a practice facility by `inspect` and `finish` only: a stand-in facility's `step` and `get_state` replies lose the keys of a report (logged, the rest as it is), `inspect` and `finish` filtered whole, a refusal whole, a graded entry's replies byte for byte untouched, a nested key not read; each text rule (`end` of the works' list, `mate.NN`, a unit's name, a safety event's text up to 200 characters) and each list rule (a wrong entry alone, cut beyond 64); the works' ends and `over_cap` refused from a facility with nothing changed, `works_fault` refunded, 24 runs refunded or not and then `practice_spent`, the refunded runs in the verdict; a practice `step` that ends a run answers its state and `inspect` gives the end report |
| `test_practice_allowance_polls_report_and_manual_problems.py` | `make_config`'s two allowance options (other numbers in the generated manual and in `status()`; refused below a run's cap, not finite, with `--stage03-plain`); the polls report on the snapshot's real modules (whatever they hold) and on doubles (empty; a stand-in's undeclared poll, a works'-side poll declared printable, a module that does not import); the manual's import problem on stderr and `--strict`; `make_config --strict`; the manual's words on an unknown call; the live deployment's clean flag from its re-computation |
| `test_kit_runs_surface_and_practice_contract.py` | a scripted session on the task's table walked reply by reply (status at every stage, every refusal provoked, the facilities' polls, the gates' replies, the delivered files, the manual) for words of a way of working a kit that is not served; the verdict's stage-03 entry; a double of a practice facility through a whole run (a report with keys outside the list stripped and logged, a draw of another purpose refused); a chain that closes for good in a running service with a practice run open (refunded before the closing lines); the deployment's own `deployment_clean` flag (absent: as before; 0: not clean, said in the diagnostic); every public poll of a real facility declared printable or named in the kept list |
| `test_held_and_limits.py` | the real worker with a missing interpreter at the real thresholds (36 failed spawns: free, free, charged and held; one move, one more charge; the answer promises no start; the interpreter back, a move brings the bench up; the replay equal); an unknown method sent to a held facility is no move; a whole verdict under a hard address-space limit at or above the ceiling and below ten times a child's limit (the children at the hard limit, no task error) |
| `test_start_line.py` | the service started as the task's setup starts it: the configuration's path and the episode's id in its environment, neither on the command line of any of its processes, the ledger bound to the episode; the options win over the environment; a start that is told no configuration ends with that reason |
| `test_agent_reach.py` | the agent's reach as the root rows judge it: a 0711 root lets another account open its files; a closed root does not; paths the agent owns fail whatever their modes; a writable folder above a root lets it be replaced (not when sticky); a named ACL read entry; the live form's reading of the account's results |

Every service a test starts is registered by the harness (`testing/harness.py`, re-exported by `tests/conftest.py`): a
finalizer of every test, the session's end, the interpreter's exit and a SIGTERM or SIGHUP of the run stop it by its
recorded group id (a run stopped by its group leaves no service, also when another package loaded the harness).

Root checks (`tests/root/run_root_checks.sh`, as root in the task image) also cover: the install contract by account
name (every plugin root and declared entry opens for the service and the parser account with no supplementary group),
the boot self-test's pass, the supervisor as a subreaper with its open-file limit raised, the numeric pins in a
facility process's environment. `run_root_checks.sh --install <the task's works.json>` runs the rows of the task's own
install instead (its configuration in the real regime, every plugin's declarations, the parser account's reads by
name of the plugin roots, the install's own prelude, every entry's program, every declared works file and every
configured asset folder, and the boot self-test of every entry as the parser account under its declared limits and the
configuration's child environment, and the agent's account: no write below a package root, an asset folder, the
configuration, the state folder or the hidden folder, no open of any folder or file below a package root or an asset
folder (each tried as the agent), no path of those trees owned by the agent, no folder above a root that the agent
owns or could rename the root in); `--dev` with it runs the rows that need no root (the agent's account judged from
owners, modes and ACL entries when it exists there; module `tests/root/agent_reach.py`). The
dummy layout's package root and asset folder are closed to the agent as in the image (`agent_account_bounds`, the
same walk), and the
verifier's lock rows lock and open its asset folder as the parser and the runner account.
