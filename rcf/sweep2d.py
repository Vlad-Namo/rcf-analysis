import numpy as np
import plotly.graph_objects as go
from scipy.spatial import Delaunay

from . import masks


def box_sweep(image, c1, c2):
    """Pixel count for every (lower, upper) pair of bounds along the c1-c2 line.

    O(span^2) box masks, where span is the red-channel distance between the
    corners — slow enough that the result is always cached.
    """
    c1 = np.asarray(c1, float)
    c2 = np.asarray(c2, float)
    gradient = (c2 - c1) / (c2[0] - c1[0])

    def on_line(x):
        return np.round(c1 + (x - c1[0]) * gradient)

    points = []
    for upper in range(int(c1[0]), int(c2[0]) + 1):
        for lower in range(int(c1[0]), upper):
            mask = masks.box_mask(image, on_line(lower), on_line(upper))
            points.append([upper, lower, int(np.count_nonzero(mask))])
    return points


def figure(points, c1, c2, title="Count vs colour window"):
    """Delaunay mesh of the sweep surface, coloured by the upper bound's RGB."""
    c1 = np.asarray(c1, float)
    span = float(c2[0] - c1[0])
    gradient = (np.asarray(c2, float) - c1) / span

    def colour_at(x):
        r, g, b = np.clip(np.round(c1 + (x - c1[0]) * gradient), 0, 255).astype(int)
        return f"rgb({r},{g},{b})"

    upper = np.array([p[0] for p in points], float)
    lower = np.array([p[1] for p in points], float)
    counts = np.array([p[2] for p in points], float)

    x = (upper - c1[0]) / span
    y = (upper - lower) / span
    triangles = Delaunay(np.column_stack([x, y]))

    fig = go.Figure(data=[go.Mesh3d(
        x=x, y=y, z=counts,
        i=triangles.simplices[:, 0],
        j=triangles.simplices[:, 1],
        k=triangles.simplices[:, 2],
        vertexcolor=[colour_at(value) for value in upper],
        opacity=1,
    )])
    fig.update_layout(title=title, scene=dict(
        xaxis_title="Distance on line", yaxis_title="Range", zaxis_title="Count",
    ))
    return fig
