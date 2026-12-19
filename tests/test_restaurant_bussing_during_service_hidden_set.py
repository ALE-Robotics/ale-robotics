"""Keep the fixed shifts and grading inputs tied to their reviewed versions."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "humanoid" / "restaurant_bussing_during_service"
PINS = {
    "tests/anchor.json": "da53322f3b1530c4a798a783b95f20aec6dee30ef8b03274e1e650509670f84e",
    "tests/bistro_cell/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "tests/bistro_cell/cell.py": "920390b51057dfba4d6855409c2dd8b3ca5fa161a1007dd631e08e74506c3a6e",
    "tests/bistro_cell/cleaning.py": "5c0437a569ea4655bc61838cebb7e1dfb5ea42764f326f559b53114f49953d6c",
    "tests/bistro_cell/control.py": "5c9046ada48dc935538340de1eaceab078ae941de25a1bf6fd2b12aa3ffd0572",
    "tests/bistro_cell/ibl.py": "3ba446576b320b31c960a068196f57b28f426f3e9fc390f4905a82eaa6a2e573",
    "tests/bistro_cell/layout.py": "b3de313e822d1cc035fc0e34f72783b570bc0e92af4380ad7f79f27cd4d7964d",
    "tests/bistro_cell/meshes.py": "e4d3c4d94e94ee6033e38355292536671483d448f720fb74ea20d6fe5362c00f",
    "tests/bistro_cell/natural_ik.py": "6a415148ab65936088ae941e54dbca152c43e175fbd35c0d51767dd1d587317b",
    "tests/bistro_cell/objects.py": "8f71af868fef74800c6fa5244b4c52cf958a0789e655c2ea2cea77d07d9ea6f0",
    "tests/bistro_cell/physics.py": "98ae43c91af2cba45e03ccf51abe856cf3747440a71803d23e5cdc9c1c1a2f8d",
    "tests/bistro_cell/props.py": "e6a79f6566c265965ca2f404086e93f20be699d4037c55be81a3d613a015904f",
    "tests/bistro_cell/reference.py": "94d97a1f1d688921bc97a05efc571b8bdec1da3f2f17823ff66743d717a01649",
    "tests/bistro_cell/render.py": "08b77f78d3cf6227917ba355de7478e91762b77007beba1135fe1fbf9f0959ee",
    "tests/bistro_cell/robot.py": "223b284fd0ce69c6ed3f6b0d7f2348d67e0bcf150acdd70e567c8e6e0e7198e8",
    "tests/bistro_cell/room.py": "09aef0153edd740bfbe19b0232f1b74e52e1c096d78dbb20523ab23d5568d1e1",
    "tests/bistro_cell/scene.py": "a0fc4910feec83fee6e70d6d523218acc18d3ea7d943f19205cd3a0946fa56a0",
    "tests/bistro_cell/scoring.py": "843abf9a6aa3023ab910959b08684d2056f22bc0cbed540566d346976c576812",
    "tests/bistro_cell/server.py": "bde60a8f1e9191d3e5e84ebe8ed2ca37c6f4a69ddc2d35c0194677317c0547e3",
    "tests/bistro_cell/service.py": "7bf5a227b5a65387398f36a8becdb70ae91511ee6c9ec72ee1466a8ef3bb7ab6",
    "tests/bistro_cell/textures.py": "bec0e80c8ee1b1cc21b15457e36fd57116a75b6c77084e84b28955c73669c1d4",
    "tests/bistro_cell/walk_core.py": "dbac8d1a656f5d93bc0354d8748091aab64b7167ed4d85d08b6f4968d5c1f729",
    "tests/given_hashes.json": "8aab264abb3e98c2b0480610c5b01feeb1dd9ac62787461e5c602776ea5c9da8",
    "tests/grader_config.json": "8f2483888ef0a5d4387f07c7c15870b7dc4cfba6dd9075f6ed7bc93560b557d1",
    "tests/hidden/seeds.json": "4eb522b40fece72a4158fb036e67c36bad337cc9a47c14bbc3cbc22635b7444b",
    "tests/review/hidden_set.md": "28cc65270dace391bdb3a8b8f782d1fb8ee501fedb0adf3094696ebd783d76cd",
    "tests/verify.py": "c8fd15f34fa7d0fa776ba76d224d2ab49e5a5c1b260590e2c2d61418272a8b93"
}


def _check_panel(task):
    for name, expected in PINS.items():
        path = task / name
        assert not path.is_symlink(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name

    data = json.loads((task / "tests/hidden/seeds.json").read_bytes())
    options = json.loads((task / "tests/grader_config.json").read_bytes())
    seeds = data["seeds"]
    assert all(type(seed) is int and seed >= 0 for seed in seeds)
    assert len(seeds) == len(set(seeds)) == options["episodes"] == 3

    def recorded_draw(index):
        label = f"restaurant_bussing_during_service hidden set v1/{index}"
        number = int(hashlib.sha256(label.encode()).hexdigest()[:12], 16)
        return 1000 + number % (2**31 - 1000)

    assert seeds == [recorded_draw(i) for i in range(3)]

    files = json.loads((task / "tests/given_hashes.json").read_bytes())
    for name, expected in files.items():
        if name.startswith("given/cell/survey/"):
            path = task / "environment/survey" / name.removeprefix("given/cell/survey/")
            assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name


def test_fixed_evaluation_set():
    _check_panel(TASK)
