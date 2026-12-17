import cv2
import numpy as np

from .masks import mask_edges


def clean_mask(mask, min_area_ratio=None):
    """Keep only the largest connected component, discarding stray specks.

    If `min_area_ratio` is given, raise when the largest component holds less
    than that fraction of the foreground — a sign the mask is genuinely split
    rather than merely noisy.
    """
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count <= 1:
        return mask.copy()

    areas = stats[1:, cv2.CC_STAT_AREA]
    largest = 1 + np.argmax(areas)

    if min_area_ratio is not None and areas.max() / areas.sum() < min_area_ratio:
        raise ValueError(
            f"largest component is only {areas.max() / areas.sum():.1%} of total foreground "
            f"— mask may be genuinely split rather than noisy"
        )

    return np.where(labels == largest, 255, 0).astype(np.uint8)


def fill_holes(mask):
    """Fill interior holes from the external contour, leaving the outline as-is."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    filled = np.zeros_like(mask)
    cv2.drawContours(filled, contours, -1, 255, thickness=-1)
    return filled


def fit_min_enclosing_circle(mask, thickness=1):
    ys, xs = np.nonzero(mask_edges(mask, thickness))
    if len(xs) == 0:
        raise ValueError("mask edge is empty — cannot fit a circle")
    (x, y), radius = cv2.minEnclosingCircle(np.column_stack([xs, ys]).astype(np.float32))
    return (float(x), float(y)), float(radius)


def circle_mask(shape, centre, radius):
    out = np.zeros(shape[:2], dtype=np.uint8)
    cv2.circle(out, (round(centre[0]), round(centre[1])), round(radius), 255, thickness=-1)
    return out


def circle_minus_mask(mask):
    """Area inside the mask's fitted circle but outside the mask itself."""
    centre, radius = fit_min_enclosing_circle(mask)
    return cv2.bitwise_xor(circle_mask(mask.shape, centre, radius), mask), centre, radius


def xor_region(lower, upper):
    """Area between the two masks, with the circle fitted to the upper one."""
    centre, radius = fit_min_enclosing_circle(upper)
    return cv2.bitwise_xor(lower, upper), centre, radius


def min_max_chords(mask, centre, angle_step=1.0, thickness=1):
    """Shortest and longest chords through `centre` between opposite edge points.

    Angles where either ray leaves the image without hitting the edge are
    skipped — which also means a crop that clips the region silently yields
    fewer samples rather than an error.
    """
    edges = mask_edges(mask, thickness)
    height, width = edges.shape[:2]
    cx, cy = centre

    def walk(angle):
        dx, dy = np.cos(angle), np.sin(angle)
        step = 0
        while True:
            step += 1
            x, y = cx + dx * step, cy + dy * step
            xi, yi = round(x), round(y)
            if not (0 <= xi < width and 0 <= yi < height):
                return None
            if edges[yi, xi] > 0:
                return float(x), float(y)

    shortest = longest = None
    for degrees in np.arange(0, 180, angle_step):
        radians = np.deg2rad(degrees)
        first, second = walk(radians), walk(radians + np.pi)
        if first is None or second is None:
            continue

        chord = {
            "endpoints": [list(first), list(second)],
            "length": float(np.round(np.hypot(second[0] - first[0], second[1] - first[1]))),
        }
        if shortest is None or chord["length"] < shortest["length"]:
            shortest = chord
        if longest is None or chord["length"] > longest["length"]:
            longest = chord

    return shortest, longest


def plot_analysis(background_image, center, radius, min_chord, max_chord,
                  circle_color="yellow", min_chord_color="red", max_chord_color="cyan",
                  show=False, dpi=100):
    """Matplotlib figure of the fitted circle and chords over a BGR image, at the
    image's native resolution. matplotlib is imported here so it stays optional."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle

    rgb_image = cv2.cvtColor(background_image, cv2.COLOR_BGR2RGB)
    h, w = rgb_image.shape[:2]

    fig = plt.figure(figsize=(w / dpi, h / dpi), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.imshow(rgb_image, aspect="equal")
    ax.axis("off")
    ax.set_xlim(0, w)
    ax.set_ylim(h, 0)

    ax.add_patch(Circle(center, radius, fill=False, color=circle_color, linewidth=2))
    ax.plot(center[0], center[1], "o", color=circle_color, markersize=4)

    if min_chord is not None:
        (x1, y1), (x2, y2) = min_chord["endpoints"]
        ax.plot([x1, x2], [y1, y2], color=min_chord_color, linewidth=2)

    if max_chord is not None:
        (x1, y1), (x2, y2) = max_chord["endpoints"]
        ax.plot([x1, x2], [y1, y2], color=max_chord_color, linewidth=2)

    if show:
        plt.show()

    return fig


def display_dual_mask_edges(image, mask_lower, mask_upper, color_lower, color_upper, thickness=1):
    """Overlay the edges of two masks on a BGR image in different colours."""
    overlay = image.copy()
    overlay[mask_edges(mask_lower, thickness) > 0] = color_lower
    overlay[mask_edges(mask_upper, thickness) > 0] = color_upper
    return overlay
