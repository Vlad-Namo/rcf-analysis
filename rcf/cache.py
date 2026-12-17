import hashlib

from . import formats, images, masks


def _key(kind, path, c1, c2, extra):
    parts = f"{kind}|{path}|{list(c1)}|{list(c2)}|{extra}"
    return hashlib.sha256(parts.encode()).hexdigest()[:16]


def _load_or_build(cfg, kind, path, c1, c2, extra, build):
    """Content-addressed cache keyed on the image and the parameters that
    actually affect the result, so a stale entry cannot be read back."""
    cached = cfg.internal_dir / "Cache" / f"{kind}_{_key(kind, path, c1, c2, extra)}.json"
    if cached.exists():
        return formats.read_json(cached)["points"]

    points = build()
    formats.write_json(cached, {"points": points, "image": str(path), "extra": extra})
    return points


def sweep_points(cfg, path, c1, c2, n):
    """[radius, count] pairs from the spherical sweep."""
    return _load_or_build(cfg, "sweep", path, c1, c2, n,
                          lambda: masks.spherical_points(images.load_rgb(path), c1, c2, n))


def box_points(cfg, path, c1, c2):
    """[upper, lower, count] triples from the 2D box-bound sweep."""
    from .sweep2d import box_sweep
    return _load_or_build(cfg, "box", path, c1, c2, "",
                          lambda: box_sweep(images.load_rgb(path), c1, c2))
