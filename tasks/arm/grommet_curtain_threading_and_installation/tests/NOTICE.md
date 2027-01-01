# Maintainer Notice — Third-Party Art & Simulation Assets

The camera render bundle (`payload/render/{room.npz, room.json, ibl.ktx}`) and the
people-facing look media for `arm/grommet_curtain_threading_and_installation` incorporate
the following third-party assets:

1. **Interior room materials and perimeter furniture** (plaster stucco walls, painted trim,
   oak window sill, exterior terrace stone, wood bench, framed mirror, wall sconces,
   woven armchair, stump side table, floor lamp, pendant ceiling lamp):
   - Source: `ArchVizPRO Interior Vol. 10 (URP)` from the project's licensed art asset bucket.
   - Note: Converted to serial material names and vertex/texture arrays in `room.npz`;
     perimeter furniture is placed outside the swept robot and curtain envelope (`>= 0.60 m`
     clearance) for visual rendering only and does not alter physics contacts.

2. **Floor parquet, curtain linen weave, sky panorama, and corner potted plant**:
   - Source: Poly Haven (`herringbone_parquet`, `rough_linen`, `citrus_orchard_puresky`,
     `potted_plant_02`), licence **CC0 1.0 Universal (Public Domain)**.

3. **Mobile FR3 Duo robot model and geometry**:
   - Source: `frankarobotics/franka_simulation` v0.1.0 release archive
     (`mobile_fr3_duo_with_vision_and_manipulation_kit-isaacsim6.tar.gz`, SHA-256 pinned in
     `environment/Dockerfile`; see `environment/simulation_assets/LICENSE`).

4. **IBL prefiltering**:
   - Generated offline with Google Filament `cmgen` v1.78.0 (Apache-2.0) from a path-traced
     6-face environment probe of the empty dressed room.
