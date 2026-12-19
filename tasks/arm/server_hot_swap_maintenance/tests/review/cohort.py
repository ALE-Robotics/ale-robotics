"""Generate a fresh cohort using the original unit distribution.

The caller records entropy and output before admission. Passing the full rehearsal
roster selects the main draw. No simulator step or controller runs in this tool.
"""

import hashlib
import json

from review.make_sets import DEV_SALT, HIDDEN_SALT, S, h64


def geometry(unit):
    features = [unit[k] for k in ('rack_dx', 'rack_dy', 'rack_dz', 'rack_yaw_deg')]
    return hashlib.sha256(json.dumps(features, sort_keys=True, allow_nan=False).encode()).hexdigest()


def draw(entropy, rehearsal):
    if len(bytes.fromhex(entropy)) != 32 or len(rehearsal) not in (0, 4):
        raise ValueError("Invalid cohort input")
    draw_unit = S.draw_unit
    identities = {1}
    layouts = set()
    for salt, count in ((DEV_SALT, 4), (HIDDEN_SALT, 24)):
        for index in range(count):
            base = h64(salt, "unit", index)
            identities.update((base, h64(salt, "episode", index)))
            layouts.add(geometry(draw_unit(base)))
            if salt == DEV_SALT:
                for k in range(6):
                    identities.add(h64(salt + "-sessions", "d%d" % (index + 1), k))
    for candidate in rehearsal:
        identities.update((candidate["seed"], candidate["unit_seed"]))
        layouts.add(candidate["geometry"])
    rows = []
    for index in range(24 if rehearsal else 4):
        seed = h64(entropy, "episode", index)
        base = h64(entropy, "unit", index)
        values = draw_unit(base)
        shape = geometry(values)
        if (base == seed or min(base, seed) < 2**32 or base in identities
                or seed in identities or shape in layouts):
            raise ValueError("Repeated work order")
        identities.update((seed, base))
        layouts.add(shape)
        rows.append(dict(index=index, unit_seed=base, seed=seed, values=values, geometry=shape))
    return dict(candidates=rows, order_key=h64(entropy, "order"))
