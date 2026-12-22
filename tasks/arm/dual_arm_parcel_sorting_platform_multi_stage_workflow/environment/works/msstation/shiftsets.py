"""What the station states about its shift sets, as public constants (the site's manual prints them; build-time tests
compare them with the hidden sets): the graded set's count and composition, the commissioning count, every
development shift's public description, and the waybill's rules.

    GRADED_SET              the graded shifts: how many, how many running and indexing lines, how many of each belt class
    COMMISSIONING_SHIFTS    the commissioning shifts of a session (the hidden development set may not state another)
    DEVELOPMENT_SHIFTS      per development shift (site 1 ..): its kind (short or full), belt class, line mode and, for
                            the short ones, its stated contents; no seed, no speed, no parcel list
    WAYBILL                 the waybill's rules the parcel generator applies
"""

__all__ = ["GRADED_SET", "COMMISSIONING_SHIFTS", "DEVELOPMENT_SHIFTS", "DEVELOPMENT_KINDS", "WAYBILL",
           "development_shift", "public_sites", "graded_set_composition", "check_commissioning_count"]

GRADED_SET = {"shifts": 8, "running": 6, "indexing": 2, "belt_classes": {"slow": 2, "medium": 3, "fast": 3}}
COMMISSIONING_SHIFTS = 12

# the kinds of development shift: "short" (one to three stated parcels, a short duration), "full" (a whole shift's list)
DEVELOPMENT_KINDS = {"short": "one to three stated parcels; at most the short duration",
                     "full": "a whole shift's list of parcels; at most a graded shift's duration"}
DEVELOPMENT_SHIFTS = (
    {"site": 1, "kind": "short", "belt_class": "slow", "line": "running", "parcels": 1,
     "contents": "one rigid parcel with its label underneath"},
    {"site": 2, "kind": "short", "belt_class": "medium", "line": "running", "parcels": 2,
     "contents": "one soft parcel with its label underneath and one rigid parcel with its label on a side face"},
    {"site": 3, "kind": "short", "belt_class": "slow", "line": "indexing", "parcels": 3,
     "contents": "a flat rigid parcel with its label not up, one parcel arriving label up and one soft parcel with its "
                 "label not up"},
    {"site": 4, "kind": "full", "belt_class": "slow", "line": "running"},
    {"site": 5, "kind": "full", "belt_class": "medium", "line": "running"},
    {"site": 6, "kind": "full", "belt_class": "fast", "line": "running"},
    {"site": 7, "kind": "full", "belt_class": "slow", "line": "indexing"},
    {"site": 8, "kind": "full", "belt_class": "fast", "line": "indexing"},
)

# the waybill (parcelkit.geometry.place_waybill): the paper, its direction in the face's plane, its skew
WAYBILL = {"papers_mm": {"100x180": [100, 180], "76x130": [76, 130]},
           "paper_choice": "either paper with equal chance where both fit on the label's face with the nominal margin "
                           "in some direction, else the paper that fits; where neither fits, the smaller one",
           "directions": "the text's up direction lies along one of the face's edges, either way, drawn among the "
                         "directions in which the paper fits",
           "skew_max_deg": 4.0}


def development_shift(site):
    """The public description of development shift ``site`` (None when the table has no such site)."""
    for d in DEVELOPMENT_SHIFTS:
        if d["site"] == int(site):
            return dict(d)
    return None


def public_sites(hidden_sites):
    """The development shifts as the site lists them: the public table's description of each site the hidden set
    serves (its own words only; nothing of the hidden rows)."""
    out = []
    for s in hidden_sites:
        d = development_shift(int(s["site"])) or {"site": int(s["site"])}
        out.append(d)
    return out


def graded_set_composition(rows):
    """{"shifts", "running", "indexing", "belt_classes"} of a graded set from its rows (each with ``belt_class`` and
    ``indexing``: the hidden seeds' rows or the packages' meta)."""
    out = {"shifts": len(rows), "running": 0, "indexing": 0, "belt_classes": {"slow": 0, "medium": 0, "fast": 0}}
    for r in rows:
        out["indexing" if r.get("indexing") else "running"] += 1
        bc = str(r.get("belt_class"))
        out["belt_classes"][bc] = out["belt_classes"].get(bc, 0) + 1
    return out


def check_commissioning_count(sites_json):
    """The commissioning count: the constant; a hidden development set that states another raises ``ValueError``."""
    n = sites_json.get("shifts") if isinstance(sites_json, dict) else None
    if n is not None and int(n) != COMMISSIONING_SHIFTS:
        raise ValueError("the development set states %r commissioning shifts; the station's count is %d"
                         % (n, COMMISSIONING_SHIFTS))
    return COMMISSIONING_SHIFTS
