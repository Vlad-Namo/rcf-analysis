import csv
import json

import cv2
import numpy as np


def _number(text):
    value = float(text)
    return int(value) if value.is_integer() else value


def write_counts(path, counts, min_count=0, meta=None):
    """Write {(r, g, b): count} as 'r,g,b,count', with '# key=value' provenance."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as handle:
        for key, value in (meta or {}).items():
            handle.write(f"# {key}={value}\n")
        for colour, count in counts.items():
            if count > min_count:
                handle.write(",".join(str(v) for v in (*colour, count)) + "\n")


def read_counts(path):
    counts = {}
    for line in path.read_text().splitlines():
        if line and not line.startswith("#"):
            *colour, count = (_number(field) for field in line.split(","))
            counts[tuple(colour)] = count
    return counts


def read_meta(path):
    meta = {}
    for line in path.read_text().splitlines():
        if not line.startswith("#"):
            break
        key, _, value = line[1:].strip().partition("=")
        meta[key] = value
    return meta


def corners_to_meta(c1, c2, padding):
    return {
        "c1": ",".join(str(float(v)) for v in c1),
        "c2": ",".join(str(float(v)) for v in c2),
        "padding": padding,
    }


def corners_from_meta(meta):
    return (np.array([float(v) for v in meta["c1"].split(",")]),
            np.array([float(v) for v in meta["c2"].split(",")]))


def write_json(path, payload, meta=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"_meta": meta, **payload} if meta else payload
    path.write_text(json.dumps(body, indent=2, sort_keys=True))


def read_json(path):
    return json.loads(path.read_text())


def write_image(path, image):
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), image)


def write_figure(path, figure, show=False):
    """Write a Plotly figure as self-contained HTML — no static-export engine,
    so no Chrome dependency, and the result stays interactive."""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.write_html(str(path))
    if show:
        figure.show()


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)


def stamp(path, digest):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(digest)


def is_current(path, digest):
    return path.exists() and path.read_text().strip() == digest
