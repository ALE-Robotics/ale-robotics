# Agent-Camera Rendering Record (`arm/grommet_curtain_threading_and_installation`)

## Renderer & Route
- **Route**: Route B (light distilled from the approved OVRTX 0.6.0 path-traced interior scene).
- **Engine**: MuJoCo 4.0.1 Filament (`mujoco.mjrf` / `mujoco-studio==4.0.1`) on Vulkan via
  Mesa CPU `lavapipe` (`VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json`,
  `LP_NUM_THREADS=8`). Depth rendering remains MuJoCo's classic renderer on the untouched
  physics model.
- **Bundle** (`payload/render/`, `24.0 MB` total): `room.npz` (`22 MB`, `125,825` triangles,
  `22` serial materials, `12` textures capped at `512 px`), `room.json`, `ibl.ktx` (`2.0 MB`).
- **IBL orientation verification**: 5-point mirror-sphere marker test passed on MuJoCo 4.0.1
  Filament CPU Vulkan with default `make_ktx_ibl.py` flags (`--azimuth cw` for cw markers ->
  center magenta, top blue, bottom yellow, right red, left cyan; `--azimuth ccw` used for the
  OVRTX 6-face probe).
- **Dithering & tone mapping**: Native `filament.dithering.type = "none"`
  (`DITHERING_TYPE_NONE`), `filament.cg.tone_mapping = "filmic"` (`TONE_MAPPER_FILMIC`),
  `filament.ao.enabled = 1` (`AMBIENT_OCCLUSION_TYPE_SCALABLE`).

## Calibration & Measurements (12 Recorded States, 48 Shots)
- **Physics & depth parity**: Physics model is never edited; classic depth parity across
  8 views before vs. after Filament rendering: `max_abs_diff = 0.00000000 m`.
- **Cue legibility (`cue_legibility.py`, 244 rows, CIELAB median dE — Ref / New / Old)**:
  - `brackets`: `agent_global` 37.8 / **51.7** / 36.7; `left_wrist` 34.5 / **57.0** / 20.4;
    `right_wrist` 33.1 / **54.7** / 19.2.
  - `eyelets`: `agent_global` 28.8 / **26.8** / 36.5; `head_zed` 33.6 / **43.8** / 37.2;
    `left_wrist` 23.4 / **35.5** / 37.8; `right_wrist` 17.3 / **31.0** / 31.2.
  - `rod`: `agent_global` 14.1 / **24.1** / 31.5; `head_zed` 18.9 / **32.8** / 45.0;
    `left_wrist` 13.6 / **26.5** / 38.6; `right_wrist` 13.7 / **31.6** / 29.6.
- **Determinism (`determinism.py`, 3 fresh processes, 16 shots)**:
  15/16 RGB frames bit-identical across all 3 fresh processes; 1 frame (`agent_global_s960`)
  exhibited minor multi-threaded `llvmpipe` edge-pixel variance. Task documentation therefore
  states explicitly that RGB colour frames are not guaranteed bit-identical across runs while
  depth, physics, and scoring are deterministic.
- **Cost & memory (Mesa lavapipe)**:
  - `open_view`: `0.37 s`; first frame shader compile: `3.82 s`.
  - Steady-state median per frame (4 CPUs, `LP_NUM_THREADS=4`): `head_zed_left_rgb` (`640x360`) `87.8 ms`,
    `left_wrist_d405_rgb` (`424x240`) `91.2 ms`, `right_wrist_d405_rgb` (`424x240`) `73.4 ms`,
    `agent_global` (`960x720`) `358.4 ms` (`0.611 s` all 4 cameras combined).
  - Steady-state 4-camera combined on 8 CPUs (`LP_NUM_THREADS=8`, matching `task.toml`):
    `531.5 ms` (`616.0 ms` under the graded service's `AF_UNIX`-only `seccomp` filter);
    end-to-end offline step time (physics + Filament RGB + EGL depth + PNG) `0.842 s/step`
    (`3,171 s` for 3,765 steps).
  - Verifier timeout re-sizing from measured Filament step time: `episode_wall_budget_s`
    raised `4000 -> 7200 s` (covers both reference episodes and a 7,200-step submission),
    `verifier_deadline_s` `8400 -> 15000 s`, `[verifier].timeout_sec` `9600 -> 16200 s`.
  - Peak RSS: `1.87 GB` (well within `32768 MB` container memory limit).

## Hidden-Set Amendment
- Only agent-camera visual rendering files and the root-owned render bundle changed; physics
  geometry, contacts, dynamics, scoring, and `tests/hidden/episodes.json` are completely
  unchanged, so hidden episode selection is invariant.
