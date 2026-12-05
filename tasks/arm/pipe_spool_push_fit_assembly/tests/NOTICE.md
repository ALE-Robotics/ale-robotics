# NOTICE - sources of this task's code and units (verify / maintainers only; never shown to the agent)

- **The robots** are the Franka Panda model of robosuite 1.5.2 (MIT), installed unmodified in the task image.
- **The cell** is built from MuJoCo primitives and a generated convex mesh (`spool_sim.py`).
- **The cameras' pictures** are drawn by `spool_render.py` (MuJoCo 3.16's Filament on lavapipe) from `spool_scene.py`,
  `spool_parts.py`, `spool_geom.py`, `spool_looks.py`, `spool_look.json` and the render bundle pinned in
  `environment/assets.sha256` (dataset `tasks/arm/pipe_spool_push_fit_assembly/payload/render/`: `room.npz` /
  `room.json`, the part of the Unity Asset Store pack "Factory Warehouse" hall round the bench with its props;
  `textures.npz`, the worktop's wood; `props.npz`, the fixed cameras' body mesh (the FLIR Blackfly model of
  clearpath_sensors_description, BSD-3-Clause); `ibl.ktx`, the image light: a path-traced probe of that hall, dome
  Poly Haven's `aerodynamics_workshop`, CC0). The drawn camera rig has contact boxes in the model
  (`spool_parts.contact_shapes`).
- **The units**: `units.json` holds the twelve hidden units (u0-u11), each `spool_sim.draw_unit(seed)` for a 64-bit
  seed keyed by the key in `hidden/units_selection.json` (os.urandom, drawn before any hidden episode was chosen).
  The commissioning service's three development units (d0-d2, `environment/commission_service/bench.json`, told to
  the agent in `environment/setup/payload/bench_units.json`) were drawn by `review/dev_units.py` from the key in
  `hidden/dev_units.json` as a Latin hypercube over the same ranges (`spool_sim.UNIT_RANGES`). Version 1's practice
  units (p0, p1) are retired.
- **The hidden episodes** (`hidden/episodes.json`, each with the opaque label the observation gives its unit) were
  chosen by `review/select_set.py` under the rule in its docstring; `hidden/episode_selection.json` is its record (the
  key, the frozen files' sha256, every candidate run). The cycle time (`episode.EPISODE_STEPS`) and the admission's
  pace bound come from `review/twins.py`'s registered procedure; its record is `hidden/cycle_time.json`. `README.md`
  says how the window, the cycle time and the set were made.
- **The code**: `spool_sim.py`, `spool_env.py` and what the cameras draw are byte-identical in tests/,
  environment/commission_service/ and solution/oracle/ (the grader, the commissioning service and the reference run
  the same simulator); `episode.py` (the end and the credit) is in tests/ and solution/oracle/ only, never in the
  agent's sandbox. A change to one copy is a change to all, and to the frozen hashes of the episode selection.
  `spool_grade.py` is the grader's episode loop; `robotics_grader/` is the repository's kit, byte-identical to
  `shared/robotics_grader/`.
- **The numerics**: `numerics_check.py` and `numerics.json` are the fingerprint the grader checks before grading (the
  image's numerics pin, environment/Dockerfile); `numerics.json` was written by `numerics_check.py --write` in the
  task image.
