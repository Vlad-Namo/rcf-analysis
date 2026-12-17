import numpy as np
import plotly.graph_objects as go
from scipy.optimize import curve_fit, minimize_scalar

from . import masks

CHANNELS = ("red", "green", "blue")


def exp_decay(x, a, b, c):
    return a * np.exp(-b * x) + c + a


def average_colour_from_radii(image, c1, c2, points, flat_threshold=0.01):
    """Mean RGB inside the spherical mask at each characteristic radius.

    If c1 < c2 elementwise the mask uses the radius directly. If c1 > c2 (a
    swapped, background-style call) the effective radius is max_rad - radius.

    Returns {"lower": (r, g, b) or None, "upper": ...}.
    """
    c1 = np.array(c1, dtype=np.float32)
    c2 = np.array(c2, dtype=np.float32)
    radii = masks.radii(np.array(masks.remove_ends(points, flat_threshold)))
    swapped = np.all(c1 > c2)

    results = {}
    for key, radius in radii.items():
        if swapped:
            radius = float(np.linalg.norm(c2 - c1)) - radius
        selected = image[masks.spherical_mask(image, c1, radius, c1, c2) == 255]

        if selected.size == 0:
            results[key] = None
            continue
        average = selected.mean(axis=0)
        results[key] = (float(average[0]), float(average[1]), float(average[2]))

    return results


def fit_exp_decay(points, p0=None):
    """Fit [x, y] rows to a*e^(-b*x) + c + a."""
    points = np.asarray(points, dtype=float)
    if p0 is None:
        p0 = (30, 0.00001, 40)
    params, _ = curve_fit(exp_decay, points[:, 0], points[:, 1], p0=p0, maxfev=10000)
    return tuple(float(v) for v in params)


def plot_fit(points, params, fig=None, name="fit", show_data=True, point_color=None, line_color=None):
    """Add data points and the fitted decay curve to a figure.

    The curve spans the figure's current x-axis range, so set that first.
    """
    points = np.asarray(points, dtype=float)
    a, b, c = params

    if fig is None:
        fig = go.Figure()

    if show_data:
        fig.add_trace(go.Scatter(
            x=points[:, 0], y=points[:, 1],
            mode="markers", name=f"{name} data", marker=dict(color=point_color),
        ))

    x_range = fig.layout.xaxis.range
    x_fit = np.linspace(x_range[0], x_range[1], 500)
    fig.add_trace(go.Scatter(
        x=x_fit, y=exp_decay(x_fit, a, b, c),
        mode="lines", name=f"{name}: {a:.3g}·e^(-{b:.3g}x)+{c:.3g}", line=dict(color=line_color),
    ))

    return fig


def mean_colour_from_counts(counts):
    """Count-weighted mean RGB of a colour-count dict.

    Used for controls, which have no exposed region for the mask pipeline to
    find and so cannot go through `average_colour_from_radii`.
    """
    total = sum(counts.values())
    if total == 0:
        return None
    weighted = sum(np.array(colour, float) * count for colour, count in counts.items())
    return tuple(float(v) for v in weighted / total)


def channel_points(observations):
    """[(rgb, dose), ...] -> one [dose, value] array per channel."""
    colours = np.array([rgb for rgb, _ in observations], dtype=float)
    doses = np.array([dose for _, dose in observations], dtype=float)
    return tuple(np.column_stack([doses, colours[:, i]]) for i in range(3))


def fit_model(observations):
    """{'red'|'green'|'blue': (a, b, c)} — one exp_decay fit per channel."""
    return dict(zip(CHANNELS, (fit_exp_decay(points) for points in channel_points(observations))))


def estimate_dose(rgb, model, bounds=(0, 500)):
    """Invert the model for a single colour.

    Each channel's residual is scaled by its own amplitude so channels with
    very different dynamic ranges contribute comparably.
    """
    def residual(x):
        return sum(((exp_decay(x, *model[name]) - value) / (abs(model[name][0]) or 1.0)) ** 2
                   for name, value in zip(CHANNELS, rgb))

    result = minimize_scalar(residual, bounds=bounds, method="bounded")
    return float(result.x) if result.success else None
