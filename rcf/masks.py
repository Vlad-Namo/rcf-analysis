import cv2
import numpy as np
import plotly.graph_objects as go


def box_mask(image, lower, upper):
    """Mask of pixels inside the per-channel range [lower, upper]."""
    return cv2.inRange(image, np.minimum(lower, upper), np.maximum(lower, upper))


def spherical_mask(image, centre, radius, box_lo=None, box_hi=None):
    """Mask of pixels within `radius` of `centre` in RGB space.

    The optional box restricts the result to the c1/c2 bounding box, which
    keeps unrelated regions (background) out once the radius grows large.
    """
    rgb = image.astype(np.float32)
    inside = np.linalg.norm(rgb - np.asarray(centre, dtype=np.float32), axis=-1) <= radius

    if box_lo is not None and box_hi is not None:
        lo = np.minimum(box_lo, box_hi).astype(np.float32)
        hi = np.maximum(box_lo, box_hi).astype(np.float32)
        inside &= np.all((rgb >= lo) & (rgb <= hi), axis=-1)

    return np.where(inside, 255, 0).astype(np.uint8)


def spherical_points(image, c1, c2, n):
    """Sweep the sphere radius from 0 to |c2 - c1|, counting selected pixels.

    Returns [radius, count] pairs with the radius unnormalised.
    """
    c1 = np.asarray(c1, dtype=np.float32)
    c2 = np.asarray(c2, dtype=np.float32)
    box_lo, box_hi = np.minimum(c1, c2), np.maximum(c1, c2)

    return [
        [float(radius), int(np.sum(spherical_mask(image, c1, radius, box_lo, box_hi) == 255))]
        for radius in np.linspace(0, float(np.linalg.norm(c2 - c1)), n)
    ]


def remove_ends(points, flat_threshold=0.01):
    """Trim the flat runs at both ends of the count-vs-radius curve.

    The saturated plateau at high radius and the empty run at low radius carry
    no information about where the exposed region ends. A step is considered
    flat when consecutive counts differ by less than `flat_threshold` of the
    maximum count, so the cut scales with image size.

    Trimming reverses the list between passes so one loop can strip both ends,
    then reverses back — the points are returned in ascending radius order.
    """
    trimmed = list(points)
    limit = flat_threshold * max(count for _, count in trimmed)
    for _ in range(2):
        for i in reversed(range(len(trimmed))):
            if abs(trimmed[i][1] - trimmed[i - 1][1]) >= limit:
                break
            trimmed.pop(i)
        trimmed.reverse()
    return trimmed


def _fit_line(points):
    return np.polyfit(points[:, 0], points[:, 1], deg=1)


def _sq_residuals(points):
    m, c = _fit_line(points)
    return np.sum((points[:, 1] - (m * points[:, 0] + c)) ** 2)


def _transfer(bin1, bin2, direction):
    """Move one point across the boundary: 'f' forward into bin2, 'b' back into bin1."""
    if direction == "f":
        return bin1[:-1], np.vstack([bin1[-1], bin2])
    return np.vstack([bin1, bin2[0]]), bin2[1:]


def _best_direction(bin1, bin2, min_size):
    current = _sq_residuals(bin1) + _sq_residuals(bin2)
    forward = backward = np.inf
    if len(bin1) > min_size:
        forward = sum(_sq_residuals(b) for b in _transfer(bin1, bin2, "f"))
    if len(bin2) > min_size:
        backward = sum(_sq_residuals(b) for b in _transfer(bin1, bin2, "b"))

    if forward < current and forward < backward:
        return "f"
    if backward < current and backward < forward:
        return "b"
    return "n"


def find_lines(points):
    """Split the curve into three segments by minimising total squared residuals.

    Starts from a 1/5 - 3/5 - 1/5 split and shuffles points across the two
    boundaries one at a time, taking the single best move each pass.
    """
    points = np.array(sorted(points, key=lambda p: p[0]))
    cut_low, cut_high = round(len(points) / 5), round(4 * len(points) / 5)
    lower, middle, upper = points[:cut_low], points[cut_low:cut_high], points[cut_high:]

    min_size = round(0.01 * len(points))
    visited = set()

    while True:
        state = (len(lower), len(lower) + len(middle))
        if state in visited:
            break
        visited.add(state)

        best_total = _sq_residuals(lower) + _sq_residuals(middle) + _sq_residuals(upper)
        best_move = None

        direction = _best_direction(lower, middle, min_size)
        if direction != "n":
            new_lower, new_middle = _transfer(lower, middle, direction)
            total = _sq_residuals(new_lower) + _sq_residuals(new_middle) + _sq_residuals(upper)
            if total < best_total:
                best_total, best_move = total, ("lm", direction)

        direction = _best_direction(middle, upper, min_size)
        if direction != "n":
            new_middle, new_upper = _transfer(middle, upper, direction)
            total = _sq_residuals(lower) + _sq_residuals(new_middle) + _sq_residuals(new_upper)
            if total < best_total:
                best_total, best_move = total, ("mu", direction)

        if best_move is None:
            break

        boundary, direction = best_move
        if boundary == "lm":
            lower, middle = _transfer(lower, middle, direction)
        else:
            middle, upper = _transfer(middle, upper, direction)

    return lower, middle, upper


def radii(points):
    """The two radii where the fitted segments intersect."""
    lower, middle, upper = find_lines(points)
    m_lower, c_lower = _fit_line(lower)
    m_middle, c_middle = _fit_line(middle)
    m_upper, c_upper = _fit_line(upper)
    return {
        "lower": (c_lower - c_middle) / (m_middle - m_lower),
        "upper": (c_upper - c_middle) / (m_middle - m_upper),
    }


def stable_bounds(bin_points, window_pct, tolerance):
    """Outermost x where the gradient first comes within `tolerance` of the
    reference gradient, scanning in from each end.

    The reference is the mean gradient over a central window covering
    `window_pct` of the points.

    Returns (x_left, x_right, ref_gradient, x, gradient); the bounds are
    None if no point ever enters tolerance.
    """
    x, y = bin_points[:, 0], bin_points[:, 1]
    gradient = np.gradient(y, x)

    n = len(x)
    mid = n // 2
    half_window = max(2, round(window_pct * n)) // 2
    ref_gradient = np.mean(gradient[max(0, mid - half_window):min(n, mid + half_window)])

    in_range = ((gradient >= ref_gradient * (1 - tolerance))
                & (gradient <= ref_gradient * (1 + tolerance)))

    left = 0
    while left < n and not in_range[left]:
        left += 1
    right = n - 1
    while right >= 0 and not in_range[right]:
        right -= 1

    x_left = x[left] if left < n else None
    x_right = x[right] if right >= 0 else None
    return x_left, x_right, ref_gradient, x, gradient


def circle_masks(image, c1, c2, points, window_pct=0.5, tolerance=0.4, flat_threshold=0.01):
    """Lower and upper spherical masks bounding the exposed region.

    Bounds come from `stable_bounds` — the gradient-tolerance method.
    """
    _, middle, _ = find_lines(np.array(remove_ends(points, flat_threshold)))
    lower_radius, upper_radius = stable_bounds(middle, window_pct, tolerance)[:2]
    return (spherical_mask(image, c1, lower_radius, c1, c2),
            spherical_mask(image, c1, upper_radius, c1, c2))


def lower_mask(image, c1, c2, points, flat_threshold=0.01):
    """Spherical mask at the lower characteristic radius.

    Uses `radii` — the line-intersection method — which is a different
    boundary definition from the one `circle_masks` uses.
    """
    radius = radii(np.array(remove_ends(points, flat_threshold)))["lower"]
    return spherical_mask(image, c1, radius, c1, c2)


def mask_edges(mask, thickness=1):
    """One-pixel boundary of a binary mask."""
    return mask - cv2.erode(mask, np.ones((3, 3), np.uint8), iterations=thickness)


def overlay(image, mask, colour=None):
    """Apply a mask to an image: keep the masked region, or paint it a solid colour."""
    if colour is None:
        return cv2.bitwise_and(image, image, mask=mask)
    out = image.copy()
    out[mask > 0] = colour
    return out


def plot_with_colour(points, c1, c2, fig=None):
    """Count vs radius as markers, each coloured by the RGB value reached by
    walking that radius from c1 toward c2. Expects normalised radii."""
    c1 = np.array(c1, dtype=np.float32)
    c2 = np.array(c2, dtype=np.float32)
    max_radius = float(np.linalg.norm(c2 - c1))
    direction = (c2 - c1) / max_radius

    def colour_at(point):
        r, g, b = np.clip(point, 0, 255).astype(int)
        return f"rgb({r},{g},{b})"

    if fig is None:
        fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=[r for r, _ in points], y=[count for _, count in points],
        mode="markers", name="sphere from c1",
        marker=dict(color=[colour_at(c1 + direction * (r * max_radius)) for r, _ in points], size=6),
    ))
    fig.update_layout(
        xaxis_title="Radius (normalized)", yaxis_title="Count",
        title="Count vs radius, sphere centered at c1",
    )
    return fig


def plot_line(points, fig=None, name="segment", color=None):
    """Add the least-squares line through a segment's points to a figure."""
    if fig is None:
        fig = go.Figure()

    m, c = np.polyfit(points[:, 0], points[:, 1], deg=1)
    x_line = np.array([points[:, 0].min(), points[:, 0].max()])
    fig.add_trace(go.Scatter(
        x=x_line, y=m * x_line + c, mode="lines", name=name,
        line=dict(color=color) if color else dict(),
    ))
    return fig
