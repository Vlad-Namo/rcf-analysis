from collections import defaultdict

import numpy as np

FIELDS = ("area", "radius", "min_chord", "max_chord")
HEADER = ["condition", "dose", "n"] + [f"{f}_{s}" for f in FIELDS for s in ("mean", "std")]
CHANNEL_HEADER = ["condition", "dose", "n"] + [f"{c}_{s}" for c in ("r", "g", "b")
                                                for s in ("mean", "std")]


def _value(result, field):
    value = result.get(field)
    return value.get("length") if isinstance(value, dict) else value


def summarise(results):
    """Group per-image measurements by (condition, dose) and reduce to mean/std.

    Standard deviations are population (ddof=0) — see PLANNED.md.
    """
    groups = defaultdict(list)
    for result in results:
        groups[(result["condition"], result["dose"])].append(result)

    rows = []
    for (condition, dose), items in sorted(groups.items()):
        row = {"condition": condition, "dose": dose, "n": len(items)}
        for field in FIELDS:
            values = [v for v in (_value(item, field) for item in items) if v is not None]
            row[f"{field}_mean"] = round(float(np.mean(values)), 3) if values else None
            row[f"{field}_std"] = round(float(np.std(values)), 3) if values else None
        rows.append(row)
    return rows


def summarise_channels(observations):
    """[(condition, dose, rgb), ...] -> mean/std per channel per group."""
    groups = defaultdict(list)
    for condition, dose, rgb in observations:
        groups[(condition, dose)].append(rgb)

    rows = []
    for (condition, dose), values in sorted(groups.items()):
        array = np.array(values, float)
        row = {"condition": condition, "dose": dose, "n": len(values)}
        for index, channel in enumerate(("r", "g", "b")):
            row[f"{channel}_mean"] = round(float(array[:, index].mean()), 2)
            row[f"{channel}_std"] = round(float(array[:, index].std()), 2)
        rows.append(row)
    return rows
