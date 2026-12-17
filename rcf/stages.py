from dataclasses import dataclass, field

import numpy as np

from . import (aggregate, background, cache, calibration, circles, colour, dose,
               formats, histograms, images, manifest, masks, plots, render, sweep2d)
from .config import Config

# One digest for the whole Output tree, so everything from a run lands
# together. The per-stage digests used for Internal artifacts exist to avoid
# recomputation; this one exists to keep a run navigable.
RUN_SECTIONS = ("colours", "colour_space", "background", "corners", "sweep",
                "measure", "dose", "histograms")


@dataclass(frozen=True)
class Context:
    config: Config
    all_entries: list = field(repr=False)
    entries: list = field(repr=False)
    selection: str = "all"
    show: bool = False
    force: bool = False


def _is_current(ctx, path, digest):
    return not ctx.force and formats.is_current(path.with_suffix(".stamp"), digest)


def _mark(path, digest):
    formats.stamp(path.with_suffix(".stamp"), digest)


def _corners_for(cfg, space):
    meta = formats.read_meta(cfg.space_dir(space) / "colours_nobg.txt")
    if "c1" not in meta:
        raise SystemExit(f"no corners recorded for space {space!r} — run 'corners' first")
    return formats.corners_from_meta(meta)


def _references(cfg, entries):
    return {space: _corners_for(cfg, space) for space in manifest.by_space(entries)}


def _methods(cfg):
    method = cfg.section("measure")["method"]
    return ["circle_minus_mask", "xor"] if method == "both" else [method]


def _run_dir(ctx, stage):
    cfg = ctx.config
    return cfg.output_dir / cfg.digest(*RUN_SECTIONS) / ctx.selection / stage


def _points(ctx, entry, c1, c2):
    return cache.sweep_points(ctx.config, entry.path, c1, c2, ctx.config.section("sweep")["n"])


# --------------------------------------------------------------------------
# colour reference
# --------------------------------------------------------------------------

def check(ctx):
    """Report what the manifest scanner found. Produces no artifacts."""
    cfg = ctx.config
    mode = cfg.section("colour_space")["mode"]
    report = manifest.summary(ctx.all_entries, manifest.backgrounds(cfg.input_dir, mode))

    print(f"{report['images']} images in {cfg.input_dir}")
    print(f"input digest {report['digest']}")
    for space in report["spaces"]:
        print(f"\nspace {space['space']}  ({space['backgrounds']} background images)")
        for group in space["groups"]:
            print(f"  {group['condition']:<14} dose {group['dose']:<6} n={group['n']:<3} "
                  + ", ".join(group["stems"]))

    if ctx.selection != "all":
        print(f"\nselection {ctx.selection!r} keeps {len(ctx.entries)}/{report['images']} images")


def colours(ctx):
    """Pool colour counts per colour space, over the full dataset."""
    cfg = ctx.config
    min_count = cfg.section("colours")["min_count"]
    digest = cfg.digest("colours", "colour_space")

    for space, entries in sorted(manifest.by_space(ctx.all_entries).items()):
        path = cfg.space_dir(space) / "colours.txt"
        if _is_current(ctx, path, digest):
            print(f"colours: {space} up to date")
            continue

        counts = colour.pool(images.load_rgb(entry.path) for entry in entries)
        formats.write_counts(path, counts, min_count, meta={
            "space": space, "images": len(entries), "min_count": min_count,
        })
        _mark(path, digest)
        kept = sum(1 for count in counts.values() if count > min_count)
        print(f"colours: {space} {kept} colours above min_count "
              f"({len(counts)} distinct) from {len(entries)} images")


def _background_reference(cfg, space, counts, reference_paths):
    """Background colour set, from supplied images if there are any, otherwise
    derived from the near-white corner of the colour cube."""
    if reference_paths:
        return (colour.pool(images.load_rgb(path) for path in reference_paths),
                f"{len(reference_paths)} images")

    side = cfg.section("background")["cube_side"]
    return background.white_corner(counts, side), f"white corner, side {side}"


def background(ctx):
    """Subtract the background reference from each space's colour counts."""
    cfg = ctx.config
    digest = cfg.digest("colours", "colour_space", "background")
    references = manifest.backgrounds(cfg.input_dir, cfg.section("colour_space")["mode"])

    for space in sorted(manifest.by_space(ctx.all_entries)):
        path = cfg.space_dir(space) / "colours_nobg.txt"
        if _is_current(ctx, path, digest):
            print(f"background: {space} up to date")
            continue

        counts = formats.read_counts(cfg.space_dir(space) / "colours.txt")
        reference, source = _background_reference(cfg, space, counts, references.get(space))
        cleaned = colour.subtract(counts, reference)

        formats.write_counts(cfg.space_dir(space) / "background.txt", reference,
                             meta={"space": space, "source": source})
        formats.write_counts(path, cleaned, meta={
            "space": space, "background": source, "removed": len(counts) - len(cleaned),
        })
        _mark(path, digest)
        print(f"background: {space} {len(counts)} -> {len(cleaned)} colours ({source})")


def corners_stage(ctx):
    """Derive the c1/c2 colour reference and record it in the colour file's header."""
    cfg = ctx.config
    padding = cfg.section("corners")["padding"]
    digest = cfg.digest("colours", "colour_space", "background", "corners")

    for space in sorted(manifest.by_space(ctx.all_entries)):
        path = cfg.space_dir(space) / "colours_nobg.txt"
        if _is_current(ctx, path.with_name("corners"), digest):
            print(f"corners: {space} up to date")
            continue

        counts = formats.read_counts(path)
        c1, c2 = colour.corners(counts, padding)
        meta = {**formats.read_meta(path), **formats.corners_to_meta(c1, c2, padding)}
        formats.write_counts(path, counts, meta=meta)
        _mark(path.with_name("corners"), digest)
        print(f"corners: {space} c1={c1.round(1).tolist()} c2={c2.round(1).tolist()}")


# --------------------------------------------------------------------------
# geometry
# --------------------------------------------------------------------------

def measure(ctx):
    """Fit a circle and chords to each selected image's exposed region."""
    cfg = ctx.config
    settings, sweep = cfg.section("measure"), cfg.section("sweep")
    methods = _methods(cfg)
    references = _references(cfg, ctx.entries)

    exposed = [entry for entry in ctx.entries if entry.dose > 0]  # controls have no region to fit
    for index, entry in enumerate(exposed, 1):
        targets = {
            method: _run_dir(ctx, "measure") / method / entry.condition / str(entry.dose)
            for method in methods
        }
        if not ctx.force and all((d / f"{entry.stem}.json").exists() for d in targets.values()):
            continue

        c1, c2 = references[entry.space]
        raw_lower, raw_upper = masks.circle_masks(
            images.load_rgb(entry.path), c1, c2, _points(ctx, entry, c1, c2),
            window_pct=settings["window_pct"], tolerance=settings["gradient_tolerance"],
            flat_threshold=sweep["flat_threshold"],
        )
        lower = circles.fill_holes(circles.clean_mask(raw_lower))
        upper = circles.fill_holes(circles.clean_mask(raw_upper))
        image = images.load_bgr(entry.path)

        if settings["debug"]:
            formats.write_image(
                _run_dir(ctx, "measure") / "debug" / entry.condition / str(entry.dose)
                / f"{entry.stem}_raw_masks.png",
                circles.display_dual_mask_edges(image, raw_lower, raw_upper,
                                                color_lower=(0, 0, 255), color_upper=(255, 0, 255)),
            )

        for method, directory in targets.items():
            region, centre, radius = (circles.circle_minus_mask(lower) if method == "circle_minus_mask"
                                      else circles.xor_region(lower, upper))
            min_chord, max_chord = circles.min_max_chords(
                lower, centre, angle_step=settings["angle_step"]
            )

            formats.write_json(directory / f"{entry.stem}.json", {
                "image": str(entry.path),
                "condition": entry.condition,
                "space": entry.space,
                "dose": entry.dose,
                "scheme": entry.scheme,
                "replicate": entry.replicate,
                "method": method,
                "centre": list(centre),
                "radius": radius,
                "min_chord": min_chord,
                "max_chord": max_chord,
                "area": int(np.count_nonzero(region)),
            })
            formats.write_image(
                directory / f"{entry.stem}.png",
                render.draw(masks.overlay(image, region, (0, 0, 255)),
                            centre, radius, min_chord, max_chord),
            )

        print(f"measure: [{index}/{len(exposed)}] "
              f"{entry.condition}/{entry.dose}/{entry.stem} r={radius:.1f}")


def aggregate_stage(ctx):
    """Reduce per-image measurements to mean/std per (condition, dose)."""
    for method in _methods(ctx.config):
        root = _run_dir(ctx, "measure") / method
        results = [formats.read_json(path) for path in sorted(root.rglob("*.json"))]
        if not results:
            raise SystemExit(f"no measurements under {root} — run 'measure' first")

        rows = aggregate.summarise(results)
        formats.write_csv(root / "aggregate.csv", aggregate.HEADER, rows)
        print(f"aggregate: {method} {len(rows)} groups from {len(results)} images")


# --------------------------------------------------------------------------
# colour response
# --------------------------------------------------------------------------

def _exposed_colour(ctx, entry, c1, c2):
    """Mean RGB inside the lower-radius mask, or None if it selects nothing."""
    return calibration.average_colour_from_radii(
        images.load_rgb(entry.path), c1, c2, _points(ctx, entry, c1, c2),
        ctx.config.section("sweep")["flat_threshold"],
    )["lower"]


def channels(ctx):
    """Mean RGB inside the exposed region, averaged per (condition, dose)."""
    references = _references(ctx.config, ctx.entries)

    observations = []
    for entry in ctx.entries:
        if entry.dose == 0:
            continue  # controls have no exposed region to measure
        rgb = _exposed_colour(ctx, entry, *references[entry.space])
        if rgb is not None:
            observations.append((entry.condition, entry.dose, rgb))

    rows = aggregate.summarise_channels(observations)
    path = _run_dir(ctx, "channels") / "channels.csv"
    formats.write_csv(path, aggregate.CHANNEL_HEADER, rows)
    print(f"channels: {len(rows)} groups from {len(observations)} images -> {path.name}")


def calibrate(ctx):
    """Fit an exponential colour response against dose, per colour space.

    Runs over the full dataset regardless of selection, for the same reason
    `corners` does — the calibration is a property of the colour space, and
    should not move when you plot a subset.
    """
    cfg = ctx.config
    digest = cfg.digest("colours", "colour_space", "background", "corners", "sweep")
    references = _references(cfg, ctx.all_entries)

    for space, entries in sorted(manifest.by_space(ctx.all_entries).items()):
        path = cfg.space_dir(space) / "model.json"
        if _is_current(ctx, path, digest):
            print(f"calibrate: {space} up to date")
            continue

        c1, c2 = references[space]
        observations = []

        controls = [entry for entry in entries if entry.dose == 0]
        if controls:
            counts = colour.pool(images.load_rgb(entry.path) for entry in controls)
            rgb = calibration.mean_colour_from_counts(counts)
            observations.extend([(rgb, 0)] * len(controls))

        for entry in entries:
            if entry.dose == 0:
                continue
            rgb = _exposed_colour(ctx, entry, c1, c2)
            if rgb is not None:
                observations.append((rgb, entry.dose))

        if len(observations) < 3:
            raise SystemExit(f"space {space!r} has too few observations to fit a model")

        model = calibration.fit_model(observations)
        formats.write_json(path, {
            "space": space,
            "model": {name: list(params) for name, params in model.items()},
            "observations": [{"rgb": list(rgb), "dose": d} for rgb, d in observations],
        })
        _mark(path, digest)
        formats.write_figure(_run_dir(ctx, "calibrate") / f"{space}.html",
                             plots.calibration_figure(model, observations), ctx.show)
        print(f"calibrate: {space} from {len(observations)} observations "
              + "  ".join(f"{n}=({a:.3g},{b:.3g},{c:.3g})" for n, (a, b, c) in model.items()))


def dose_stage(ctx):
    """Reconstruct a per-pixel dose surface for each selected image."""
    cfg = ctx.config
    settings = cfg.section("dose")

    models = {}
    for space in sorted(manifest.by_space(ctx.entries)):
        path = cfg.space_dir(space) / "model.json"
        if not path.exists():
            raise SystemExit(f"no model for space {space!r} — run 'calibrate' first")
        models[space] = {name: tuple(params)
                         for name, params in formats.read_json(path)["model"].items()}

    for index, entry in enumerate(ctx.entries, 1):
        rgb, model = images.load_rgb(entry.path), models[entry.space]
        heights = (dose.height_map_perpixel(rgb, model) if settings["method"] == "perpixel"
                   else dose.height_map(rgb, model, n_grid=settings["n_grid"]))
        path = _run_dir(ctx, "dose") / entry.condition / str(entry.dose) / f"{entry.stem}.html"
        formats.write_figure(path, dose.surface_figure(
            heights, f"{entry.condition} dose {entry.dose} — {entry.stem}"), ctx.show)
        print(f"dose: [{index}/{len(ctx.entries)}] {entry.condition}/{entry.dose}/{entry.stem} "
              f"range {heights.min():.0f}..{heights.max():.0f}")


# --------------------------------------------------------------------------
# figures
# --------------------------------------------------------------------------

def histograms_stage(ctx):
    """Channel histograms with Gaussian fits, pooled per (condition, dose)."""
    cfg = ctx.config
    bin_size = cfg.section("histograms")["bin_size"]
    references = _references(cfg, ctx.entries)

    for (condition, dose), entries in sorted(manifest.by_dose(ctx.entries).items()):
        if dose == 0:
            continue

        pooled = []
        for entry in entries:
            c1, c2 = references[entry.space]
            image = images.load_rgb(entry.path)
            mask = masks.lower_mask(image, c1, c2, _points(ctx, entry, c1, c2),
                                    cfg.section("sweep")["flat_threshold"])
            selected = image[mask == 255]
            if selected.size:
                pooled.append(selected)

        if not pooled:
            continue

        pixels = np.vstack(pooled)
        fig, stats = histograms.plot_all_channel_histograms(pixels, bin_size)
        directory = _run_dir(ctx, "histograms") / condition

        formats.write_json(directory / f"{dose}.json", {
            "condition": condition, "dose": dose, "images": len(entries),
            "pixels": int(len(pixels)), "channels": stats,
            "combined_std": histograms.combined_std(stats),
        })
        formats.write_figure(directory / f"{dose}.html",
                             histograms.with_combined_std(fig, stats), ctx.show)
        print(f"histograms: {condition}/{dose} {len(pixels)} pixels "
              f"combined std {histograms.combined_std(stats):.2f}")


def sweep2d_stage(ctx):
    """Surface of pixel count against both colour-window bounds."""
    references = _references(ctx.config, ctx.entries)

    for index, entry in enumerate(ctx.entries, 1):
        c1, c2 = references[entry.space]
        points = cache.box_points(ctx.config, entry.path, c1, c2)
        path = _run_dir(ctx, "sweep2d") / entry.condition / str(entry.dose) / f"{entry.stem}.html"
        formats.write_figure(path, sweep2d.figure(
            points, c1, c2, f"{entry.condition} dose {entry.dose} — {entry.stem}"), ctx.show)
        print(f"sweep2d: [{index}/{len(ctx.entries)}] "
              f"{entry.condition}/{entry.dose}/{entry.stem} {len(points)} points")


def cloud(ctx):
    """3D scatter of each colour space's distribution in RGB space."""
    cfg = ctx.config
    for space in sorted(manifest.by_space(ctx.all_entries)):
        counts = formats.read_counts(cfg.space_dir(space) / "colours_nobg.txt")
        path = _run_dir(ctx, "cloud") / f"{space}.html"
        formats.write_figure(path, plots.colour_cloud(counts, f"{space} colour distribution"),
                             ctx.show)
        print(f"cloud: {space} {len(counts)} colours -> {path.name}")


STAGES = {
    "check": check,
    "colours": colours,
    "background": background,
    "corners": corners_stage,
    "measure": measure,
    "aggregate": aggregate_stage,
    "channels": channels,
    "calibrate": calibrate,
    "dose": dose_stage,
    "histograms": histograms_stage,
    "sweep2d": sweep2d_stage,
    "cloud": cloud,
}

REQUIRES = {
    "background": ("colours",),
    "corners": ("background",),
    "measure": ("corners",),
    "aggregate": ("measure",),
    "channels": ("corners",),
    "calibrate": ("corners",),
    "dose": ("calibrate",),
    "histograms": ("corners",),
    "sweep2d": ("corners",),
    "cloud": ("background",),
}
