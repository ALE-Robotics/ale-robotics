"""Check all bore outlines from nominal views in the task image."""

from pathlib import Path
import os

tests = Path(__file__).resolve().parents[1]
os.chdir(tests)
import sys, json, numpy as np

sys.path[:0] = [str(tests), str(tests.parent / "solution/calibrate")]
import plate_job as pj, reference as ref, cell_camera as cam, calib_cell as cc

units = json.load(open("hidden/units.json"))["graded"]
for j, seed in enumerate(units.values()):
    unit = cc.draw_unit(seed)
    c = cc.Cell(unit, session=1)
    # Only inspect ordinary rendered images at the existing reference's nominal study viewpoints.
    cand = pj.view_candidates(ref, ref.nominal_x(), c.tool, c.temp, np.random.default_rng(31337))
    views = pj.spread(cand, 3)
    assert len(views) == 3
    rim, centres = pj.rim_points(unit["plate"]["pose"], n=48)
    evidence = []
    for v in views:
        c.q = v["q"].copy()
        c.s = v["pre"].copy()
        img = c.image()["image"]
        R, O = c.image_truth[-1]

        def pixels(p):
            return np.stack(cam.project(unit["camera"]["optics"], (p - O) @ R), axis=-1)

        uv = pixels(rim)
        centre = pixels(centres)

        def sample(x):
            i = np.rint(x).astype(int)
            assert np.all((i >= 0) & (i < np.array(img.shape[::-1])))
            return img[i[..., 1], i[..., 0]].astype(float)

        d = uv - centre[:, None]
        err = np.linalg.norm(d, axis=-1)
        contrast = np.abs(sample(uv + d * 0.25) - sample(uv - d * 0.25))
        evidence.append(np.column_stack((2 * err.min(axis=1), np.median(contrast, axis=1))))
    x = np.array(evidence)
    print(
        json.dumps(
            dict(
                index=j,
                count=len(centres),
                views=len(views),
                minimum_width=round(x[:, :, 0].min(), 3),
                weakest_best_edge=round(x[:, :, 1].max(axis=0).min(), 3),
                well_lit=int((x[:, :, 1].max(axis=0) > 10).sum()),
            )
        ),
        flush=True,
    )
    assert len(centres) == 8 and (x[:, :, 1].max(axis=0) > 10).all()
