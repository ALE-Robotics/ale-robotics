"""Guard the terrain panel registered before the reference measurement."""

import hashlib
from pathlib import Path


def test_fixed_terrain_panel():
    task = Path(__file__).resolve().parents[1] / "tasks/quadruped/quadruped_morphology_for_terrain"
    panel = task / "tests/hidden/terrain-seeds.json"
    assert hashlib.sha256(panel.read_bytes()).hexdigest() == "5bbfa072c78684f2bcdfe226fe9e907fe82d88119784539b083dbac7a78432b9"
