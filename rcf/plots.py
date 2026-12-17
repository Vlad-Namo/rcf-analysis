import math

import plotly.graph_objects as go

from .calibration import CHANNELS, channel_points, plot_fit

AXES = dict(
    xaxis=dict(title="Red", range=[0, 255]),
    yaxis=dict(title="Green", range=[0, 255]),
    zaxis=dict(title="Blue", range=[0, 255]),
    aspectmode="cube",
)


def colour_cloud(counts, title="Colour distribution", max_size=10):
    """3D RGB scatter, marker size scaled by the log of each colour's count."""
    points = list(counts)
    values = list(counts.values())
    scale = math.log1p(max(values))

    fig = go.Figure(data=[go.Scatter3d(
        x=[p[0] for p in points], y=[p[1] for p in points], z=[p[2] for p in points],
        mode="markers",
        marker=dict(
            size=[max_size * math.log1p(v) / scale for v in values],
            color=[f"rgb({p[0]},{p[1]},{p[2]})" for p in points],
            opacity=0.9, line=dict(width=0),
        ),
    )])
    fig.update_layout(title=title, scene=AXES)
    return fig


def calibration_figure(model, observations):
    """Per-channel data and fitted decay curves on a fixed 0-200 x 0-255 frame."""
    fig = go.Figure()
    fig.update_xaxes(range=[0, 200])
    fig.update_yaxes(range=[0, 255])

    for name, points in zip(CHANNELS, channel_points(observations)):
        plot_fit(points, model[name], fig=fig, name=name, point_color=name, line_color=name)

    fig.update_layout(
        title="Channel fits", xaxis_title="value", yaxis_title="average channel intensity",
        paper_bgcolor="black", plot_bgcolor="black", font=dict(color="white"),
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)
    return fig
