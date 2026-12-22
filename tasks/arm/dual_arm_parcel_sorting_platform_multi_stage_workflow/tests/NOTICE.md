# NOTICE (grader-side; never staged into the agent's home)

The assembly cell's two robots are the MuJoCo Menagerie `franka_emika_panda` model (Apache-2.0; its LICENSE ships in
the fetched `panda/` folder), used unmodified. The cell's scenery (the factory hall, the bench top's maps) and the
station's render bundle are the fetched assets of two arm tasks of this benchmark,
`robotic_arm_full_assembly_openarm_panda` and `dual_arm_parcel_sorting_on_conveyor`, under the terms stated in those
two tasks' `tests/NOTICE.md` files.

This task's one list, environment/assets.sha256, names every file the image fetches: those assets, the catalogue's
meshes (the agent's `given/design/catalogue/meshes/` and the works' `mskit/catalogue/meshes/`, the same files), the
survey pack's pictures (the agent's `given/site/survey/`) and the parcel kit's three fonts (the works'
`msstation/parcelkit/fonts/`). Each is checked against its sha256 when the image is built, and the verifier checks
its copy of the works' fetched files against `works_fetched.sha256`.

The joint modules and the end effector of the catalogue carry their makers' designations and published figures (they
are bought parts); their meshes are the makers' published model files.

The parcel kit of the station (`msstation/parcelkit/`) is original; its fonts are under the Apache License 2.0
(`parcelkit/fonts/LICENSE-fonts.txt`). The carrier on the waybills is fictional.
