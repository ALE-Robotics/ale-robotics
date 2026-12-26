"""A nominal picking and packing check for order generation, without cell seeds or physics."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "solution/controller"))
from controller import Controller


def feasible(order, catalog):
    """Use the shipped four-place sorting window and placement geometry with perfect transfers."""
    robot = Controller()
    robot.pyaw = 0.0
    items = robot.s.buffer

    def place(carton, plan, limit):
        _, quarter, u, v, z, supports = plan
        a, b = carton["L"], carton["W"]
        if quarter:
            a, b = b, a
        robot.s.packer.add(
            a, b, u, v, z, carton["H"], carton["mass"], limit, supports, carton["coms"][quarter]
        )

    def take(index):
        c = items[index]
        place(c, *robot._plan(c))
        items[index] = None

    for i, kind in enumerate(order):
        d = catalog[kind]
        a, b, h = d["size"]
        carton = dict(
            L=a, W=b, H=h, mass=d["mass"], com=d["com"], limit=d["stack_limit"], yaw=0.0, tool_yaw=0.0
        )
        strength = robot._strength(carton)
        if None not in items:
            j = robot._next_from_buffer(stronger_than=strength)
            if j is None and robot._plan(carton)[0] is None:
                j = robot._next_from_buffer()
            if j is not None:
                take(j)
        plan, limit = robot._plan(carton)
        if None in items and (plan is None or (i + 1 < len(order) and strength < 40)):
            items[items.index(None)] = carton
        elif plan is not None:
            place(carton, plan, limit)
        else:
            return False
    while any(items):
        j = robot._next_from_buffer(final=True)
        if j is None:
            return False
        take(j)
    return True
