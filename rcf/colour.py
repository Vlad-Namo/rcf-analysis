import numpy as np


def colour_counts(image):
    """Count each RGB triple in an image.

    Pixels with any channel at 255 are dropped, which discards clipped pixels
    along with the white background — see PLANNED.md.
    """
    pixels = image.reshape(-1, 3)
    colours, counts = np.unique(pixels[(pixels < 255).all(axis=1)], axis=0, return_counts=True)
    return {tuple(int(v) for v in colour): int(count) for colour, count in zip(colours, counts)}


def merge(total, new):
    for colour, count in new.items():
        total[colour] = total.get(colour, 0) + count
    return total


def pool(images):
    total = {}
    for image in images:
        merge(total, colour_counts(image))
    return total


def subtract(counts, background):
    """Drop colours present in the background reference, and pure black.

    Matching is on exact RGB triples, so near-background colours survive and
    genuine low-dose colours that coincide with background are lost.
    """
    return {colour: count for colour, count in counts.items()
            if colour not in background and any(colour)}


def corners(counts, padding=0):
    """Diagonal corners of the colour cloud's axis-aligned bounding box.

    c1 is the dark end, c2 the light end. Per-channel min/max, so a single
    outlying pixel stretches the reference for the whole space.
    """
    colours = np.array(list(counts), dtype=float)
    return colours.min(axis=0) - padding, colours.max(axis=0) + padding
