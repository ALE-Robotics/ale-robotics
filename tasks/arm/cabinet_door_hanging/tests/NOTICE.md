# NOTICE - sources of this task's code and units (verify / maintainers only; never shown to the agent)

- **The robots** are the Franka Panda model of robosuite 1.5.2 (MIT), installed unmodified in the task image.
- **The cell** the simulation touches is built from MuJoCo primitives (`door_sim.py`).
- **The cameras' pictures** are drawn by `door_render.py` (MuJoCo 3.16's Filament on lavapipe) from `door_scene.py`,
  `door_parts.py`, `door_geom.py`, `door_looks.py`, `door_look.json` and the render bundle pinned in
  `environment/assets.sha256` (dataset `tasks/arm/cabinet_door_hanging/payload/render/`: `room.npz` / `room.json`,
  the living room and kitchen of the Unity Asset Store pack "ArchVizPRO Interior Vol.6", decimated; `textures.npz`,
  oak maps from Poly Haven's `oak_veneer_05`, CC0; `ibl.ktx`, a path-traced light probe of that room). The same
  scene is the one of the task's demonstration video.
- **The units**: `units.json` holds the twelve hidden units (u0-u11), each `door_sim.draw_unit(seed)` for a 64-bit seed
  keyed by the key in `hidden/units_selection.json` (os.urandom, drawn before any hidden episode was chosen);
  `environment/setup/payload/units.json` holds the two practice units (p0 = `draw_unit(1)`, p1 = `draw_unit(9)`).
  Practice and hidden units are drawn from the same ranges (`door_sim.N_KN_SET`, `HB_SET`, `HT_SET`,
  `PIN_CLASSES`, `UNIT_RANGES`).
- **The hidden episodes** (`hidden/episodes.json`) were chosen by `review/select_set.py` under the rule in its
  docstring; `hidden/episode_selection.json` is its record (the key, the frozen files' sha256, every candidate run).
- **The code**: `door_sim.py`, `door_env.py` and `episode.py` are byte-identical in tests/, environment/setup/payload/
  and solution/oracle/ (the grader, the agent and the reference run the same simulator); a change to one is a change
  to all three, and to the frozen hashes of the episode selection. `door_grade.py` is the grader's episode loop;
  `robotics_grader/` is the repository's kit, byte-identical to `shared/robotics_grader/`.
- **The numerics**: `numerics_check.py` and `numerics.json` are the fingerprint the grader checks before grading (the
  image's numerics pin, environment/Dockerfile); `numerics.json` was written by `numerics_check.py --write` in the
  task image.

## 2026-12-16: the vacuum cup's moment limit is stated as the cell applies it (7.5 N m)

- **What was wrong.** `instruction.md` and `environment/setup/payload/task_card.md` said the seal breaks when the
  held load stays above 150 N or 15 N m. The cell holds a sealed door through a MuJoCo weld (`door_sim.py`,
  `vac_door` / `vac_old`, written at the seal with torquescale 1, its anchor the cup's face centre).
  `World.cup_load()` returns the norms of the weld's rows of `efc_force`, the three translation rows first and the
  three rotation rows second, and `World._vacuum()` compares the second with `CUP_MAX_TORQUE = 15.0`. MuJoCo writes
  a weld's orientation error as the vector part of a quaternion, so the rotation rows read twice the moment the weld
  transmits: the seal lets go when the moment about the cup's face centre stays above 7.5 N m for 20 ms. The
  translation rows are in newtons; the 150 N was right.
- **Measured** in the task's own cell, in the task image (MuJoCo 3.16.0, `door_sim.py` as it is): the practice unit
  p1's door (`environment/setup/payload/units.json`) held by the cup alone in an episode without jitter, the cup's
  centre 50, 100 and 150 mm from the hinge axis at the door's mid-height, then a downward force at the door's centre
  of mass raised by 2 N/s until the cell's rule broke the seal. In every substep of the three ramps (with the couple
  above 0.5 N m) the rotation rows' norm was 2.0000 times the couple the weld puts on the door about the cup's face
  centre; in the 20 ms the rule counted before each break that couple was 7.4999 to 7.5096 N m; the translation rows
  were at most 47.72 N; the right wrist sensor's change since the seal, moved to the cup's face centre, was within
  0.08 N m of the couple. At rest, at five cup places, no contact touched the held door.
- **What changed.** The instruction and the task card say 7.5 N m. The task card adds, after that sentence, that the
  constant `CUP_MAX_TORQUE = 15.0` is compared with the norm of the rotation rows, which read twice the moment; that
  the second number of `cup_load()`, of `cup_peak` and of each pair in `state()["win"]` is on that doubled scale; and
  that the wrist's `wrench` gives its torque in N m. The repository's
  `tests/test_cabinet_door_hanging_cup_moment_limit.py` holds both documents to the cell's constant.
- **What stays.** No code changes. `door_sim.py`, `door_env.py` and `episode.py` (three byte copies each), the
  grader, the reference, the hidden units and episodes, `hidden/episode_selection.json` and its frozen hashes,
  `anchor.json` and the credit are byte for byte as before; the seal lets go where it always did. The task image is
  the same: `environment/setup/` is not in its build context, and no file the image is built from changes.
- **The published rows.** The spec hash moves because `instruction.md` changes (`identity-history.json` records the
  new identity). The five published rows of this task become rows measured before the corrected sentence, on the
  same cell, set and credit; no agent is run again for this change.
- **Not changed, deliberately.** The simulator's docstring and comments (`door_sim.py` lines 12-14, 98, 692 and 721)
  still call the constant and the reading the moment at the cup, in N m: `door_sim.py` is among the files
  `hidden/episode_selection.json` freezes, and a change to a frozen file voids the draw (`review/select_set.py`,
  rule 5). The task card's new sentence says what the constant and the readings are.
