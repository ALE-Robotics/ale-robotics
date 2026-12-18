# Pre-Registered Hidden Set Selection Rule (`swarm_uwb_cooperative_localization`)

Registered on 2026-12-02 before drawing any real OS-entropy candidate seed.

## 1. Graded structure and cells

- Graded set size: **3 hidden flights** (`cell = 0, 1, 2`), each of duration `150.0 s` (`8` drones, `6` wall beacons, `10 Hz` output grid = `12,000` rows per flight, `36,000` rows total), matching `instruction.md` and `tests/grader_config.json`.
- Candidate pool size: **6 candidate draws** (`draw = 0 .. 5`), drawn in order from OS entropy (`os.urandom(8)` mapped to uniform 62-bit integers in `[2**32, 2**62)`).
- Excluded seed sets:
  - Agent-visible payload seeds: `{11, 22, 33}` (`tests/gen/make_flights.py`).
  - Rehearsal seed range: `[1000, 1100)` (`select_set.py --rehearse` exercises the full admission pipeline on deterministic seeds `1000 .. 1005` before the real draw).
  - Duplicate seeds within the pool are rejected before simulation.

## 2. Candidate admission criteria

Each candidate `draw` is simulated once under the task's numerics pin (`OPENBLAS_CORETYPE=Haswell`, `OPENBLAS_L2_SIZE=256`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NPY_DISABLE_CPU_FEATURES="AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL"`) using `world.generate_flight` and `world.simulate_sensors`, staged via `flightio.write_flight`, and solved once by the token-privileged reference localizer (`solution/oracle/localize.py` with `world.oracle_calibration`).

A candidate passes admission (`keep_clauses == []`) if and only if all of the following hold:

1. `all_takeoff`: every drone reaches height `max_z > 1.5 m` and traverses 3-D path length `>= 35.0 m` over the `150.0 s` flight.
2. `rack_free`: no 10 Hz truth sample of any drone lies strictly inside any warehouse rack bounding box (`world.inside_rack`).
3. `uwb_coverage`: total logged UWB ranges `>= 12,000`, and the fraction of ranges whose straight segment intersects at least one rack lies in `[0.15, 0.65]` (both line-of-sight and rack-occluded non-line-of-sight regimes active).
4. `flow_coverage`: every drone has `>= 2,000` finite optical-flow samples over the `7,500` 50 Hz ticks.
5. `reference_solvable`: the privileged reference localizer completes in `< 180.0 s` with `12,000 / 12,000` finite rows and per-flight 3-D `RMSE <= 0.050 m`.

## 3. Order of admission and fallback

- Candidates are evaluated in drawn order `draw = 0, 1, ..., 5`.
- The **first 3 candidates** with `keep_clauses == []` are assigned in order to `cell = 0, 1, 2`; remaining candidates in the pool still run so the hollowing comparison compares kept flights against the full pool.
- Fallback: if fewer than 3 of the 6 candidates pass admission, stop without selecting from the opened pool, diagnose the failing clause, record a dated amendment, and draw a fresh disjoint pool.

## 4. Hollowing check and freeze

- `selection.json` records `prereg_sha256`, `world_sha256`, every candidate's summary statistics (kept and unkept), and `flights_sha256`.
- `flights.json` records `format = "swarm_uwb_hidden_flights/1"`, `world_sha256`, and for each `cell in 0..2` its `id`, `cell`, `seed`, and `flight_sha256` (canonical sha256 over staged flight files and 10 Hz truth positions).
- Neither `selection.json` nor `flights.json` is agent-visible (`tests/hidden/` is staged only in the separate verifier sandbox as root-owned `/opt/ale/tests/hidden/`).
