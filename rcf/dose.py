import numpy as np
import plotly.graph_objects as go

from .calibration import CHANNELS, estimate_dose, exp_decay


def height_map(rgb, model, bounds=(-100, 500), n_grid=2000, chunk=5000):
    """Estimate dose per pixel by grid search over the fitted model.

    Residuals are normalised per channel by that channel's amplitude. Pixels
    are processed in blocks because the residual matrix is (chunk, n_grid) —
    the whole image at once would be gigabytes.
    """
    grid = np.linspace(*bounds, n_grid)
    predicted = np.array([exp_decay(grid, *model[name]) for name in CHANNELS])
    scales = np.array([abs(model[name][0]) or 1.0 for name in CHANNELS])

    pixels = rgb.reshape(-1, 3).astype(np.float64)
    out = np.empty(len(pixels))

    for start in range(0, len(pixels), chunk):
        block = pixels[start:start + chunk]
        residual = np.zeros((len(block), n_grid))
        for i in range(3):
            residual += ((predicted[i][None, :] - block[:, i:i + 1]) / scales[i]) ** 2
        out[start:start + chunk] = grid[residual.argmin(axis=1)]

    return out.reshape(rgb.shape[:2])


def height_map_perpixel(rgb, model, bounds=(-100, 500)):
    """Estimate dose per pixel with one bounded scalar minimisation each.

    Exact to the optimiser's tolerance rather than the grid's, and far slower.
    Pixels with no solution are set to -100 so the surface stays complete.
    """
    heights = np.full(rgb.shape[:2], -1.0)
    for row in range(rgb.shape[0]):
        for col in range(rgb.shape[1]):
            estimate = estimate_dose(rgb[row, col], model, bounds)
            heights[row, col] = estimate if estimate is not None else -100.0
    return heights


def surface_figure(heights, title="Estimated height surface", colorscale="Viridis"):
    fig = go.Figure(data=[go.Surface(z=heights, colorscale=colorscale)])
    fig.update_layout(
        title=title,
        scene=dict(xaxis_title="col", yaxis_title="row", zaxis_title="estimated x"),
    )
    return fig
