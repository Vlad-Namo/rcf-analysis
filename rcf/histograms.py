import numpy as np
import plotly.graph_objects as go
from scipy.optimize import curve_fit


def gaussian(x, amp, mean, sigma):
    return amp * np.exp(-((x - mean) ** 2) / (2 * sigma ** 2))


def fit_gaussian(values, bin_size, return_params=False):
    """Bin one channel's values, fit a Gaussian, and derive mean/std/FWHM.

    With `return_params`, also returns the raw (amp, mean, sigma) fit.
    """
    bins = np.arange(0, 255 + bin_size, bin_size)
    counts, edges = np.histogram(values, bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2

    sigma0 = values.std() if values.std() > 0 else 1.0
    params, _ = curve_fit(gaussian, centers, counts, p0=(counts.max(), values.mean(), sigma0),
                          maxfev=10000)
    amp, mean, sigma = params

    stats = {
        "mean": float(mean),
        "std": float(abs(sigma)),
        "fwhm": float(2 * np.sqrt(2 * np.log(2)) * abs(sigma)),
        "data_mean": float(values.mean()),
        "data_std": float(values.std()),
    }
    return (stats, (amp, mean, sigma)) if return_params else stats


def plot_channel_histogram(values, channel_name, bin_size, fig=None, color=None, annotation_y=0.95):
    """One channel's histogram with its Gaussian fit and a stats annotation."""
    if fig is None:
        fig = go.Figure()

    fig.add_trace(go.Histogram(
        x=values, xbins=dict(start=0, end=255, size=bin_size),
        name=channel_name, marker=dict(color=color), opacity=0.6,
    ))

    bins = np.arange(0, 255 + bin_size, bin_size)
    _, edges = np.histogram(values, bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2
    stats, gauss_params = fit_gaussian(values, bin_size, return_params=True)

    x_fit = np.linspace(centers.min(), centers.max(), 1000)
    fig.add_trace(go.Scatter(
        x=x_fit, y=gaussian(x_fit, *gauss_params),
        mode="lines", name=f"{channel_name} fit", line=dict(color=color),
    ))

    fig.add_annotation(
        xref="paper", yref="paper", x=1.02, y=annotation_y,
        xanchor="left", yanchor="top", showarrow=False, align="left",
        text=(f"<b>{channel_name}</b><br>"
              f"mean: {stats['mean']:.2f}<br>"
              f"std: {stats['std']:.2f}<br>"
              f"FWHM: {stats['fwhm']:.2f}"),
        font=dict(color=color if color else "black"),
    )

    fig.update_layout(
        barmode="overlay", title="Channel histograms",
        xaxis_title="pixel value", yaxis_title="count", margin=dict(r=150),
        paper_bgcolor="black", plot_bgcolor="black", font=dict(color="white"),
        xaxis=dict(gridcolor="rgb(60,60,60)"), yaxis=dict(gridcolor="rgb(60,60,60)"),
    )
    return fig


def plot_all_channel_histograms(values_rgb, bin_size):
    """Overlaid R/G/B histograms with fits, plus the per-channel stats."""
    fig = go.Figure()
    for index, (name, y) in enumerate((("red", 0.75), ("green", 0.65), ("blue", 0.55))):
        fig = plot_channel_histogram(values_rgb[:, index], name, bin_size, fig=fig, color=name,
                                     annotation_y=y)

    stats = {name: fit_gaussian(values_rgb[:, index], bin_size)
             for index, name in enumerate(("red", "green", "blue"))}
    return fig, stats


def combined_std(stats):
    return float(np.linalg.norm([stat["std"] for stat in stats.values()]))


def with_combined_std(fig, stats):
    """Annotate the combined standard deviation and drop the grid."""
    fig.add_annotation(
        xref="paper", yref="paper", x=1.02, y=0.45,
        xanchor="left", yanchor="top", showarrow=False, align="left",
        text=f"<b>Combined st. dev.</b><br>{combined_std(stats):.2f}",
        font=dict(color="white"),
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)
    return fig
