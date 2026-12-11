# NOTICE - sources

- **The robots** are the Franka Panda model of robosuite 1.5.2 (MIT), installed unmodified in the task image; the
  commissioning benches and the grader's counters load its model files (robosuite itself is not imported).
- **Everything else on the counter** (the jars, their lids and labels, the tray, the refill pieces) is built from
  MuJoCo primitives by the counter's simulator; no third-party assets.
- **The kitchen in the cameras' images** (scenery only, nothing of it is simulated): the house and kitchen of the
  Unity Asset Store pack "ArchVizPRO Interior Vol.6" (meshes decimated, base-colour maps), the counter's oak top from
  Poly Haven's `oak_veneer_05` (CC0), and an image light from a path-traced probe of that kitchen under Poly Haven's
  sky `kloofendal_48d_partly_cloudy_puresky` (CC0). The renderer is MuJoCo 3.16's Filament module (Apache-2.0) on
  Mesa's lavapipe.
- **The commissioning benches** (`bench_units.json`) are three development jar sets drawn over the ranges of the
  equipment sheets, none of them a scored unit.
