"""Local protocol checks on synthetic cells, with no graded instances or simulator credentials printed."""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "environment/setup/lab"))

import calib_plugin as plugin  # noqa: E402
from alelab import server  # noqa: E402


def lab(path):
    data = {"practice": {"p1": 10}, "graded": {"u1": 11}}
    return plugin.make_plugin(data, server.Api({"ledger": str(path)}))


def image(service, session, **extra):
    command = service.validate_action(dict(do="image", **extra))
    reply, done = session.step(command)
    assert not done
    return server.build_payload(service.SCHEMA, "step", reply)


def check(folder):
    ordinary = lab(folder / "ordinary.json")
    reference = lab(folder / "reference.json")
    assert server.check_validation_consistency(ordinary, ordinary.instance_ids(), ordinary.MESSAGES)[0]
    token = (ROOT / "solution/oracle_token").read_text().strip()
    for bad in ("", "0" * 64, "a" * 300, None, {}, "x" * 63 + "é"):
        try:
            ordinary.validate_action({"do": "image", "token": bad})
        except server.BadRequest:
            continue
        raise AssertionError("invalid reference authorization")
    plain, reset = ordinary.reset("u1")
    assert "registration" not in server.build_payload(ordinary.SCHEMA, "reset", reset)
    privileged, _ = reference.reset("u1")
    public = image(ordinary, plain)
    registered = image(reference, privileged, token=token)
    assert public.pop("registration") == []
    assert registered.pop("registration") == list(privileged.cell.unit["plate"]["pose"])
    assert public == registered and public["images_used"] == 1
    assert image(reference, privileged)["registration"] == []
    serviced, _ = reference.reset("u1-serviced")
    refused = image(reference, serviced, token=token)
    assert refused["registration"] == [] and refused["refused"] == "no_images"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("PASS: authorization, reply schema, budget, ordinary observations and service refusal")
