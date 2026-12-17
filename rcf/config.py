import hashlib
import json
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULTS = {
    "paths": {"input": "Input", "internal": "Internal", "output": "Output"},
    "colour_space": {"mode": "separate"},
    "colours": {"min_count": 5},
    "background": {"cube_side": 100},
    "corners": {"padding": 20},
    "sweep": {"n": 200, "flat_threshold": 0.01},
    "measure": {
        "method": "circle_minus_mask",
        "window_pct": 0.5,
        "gradient_tolerance": 0.4,
        "angle_step": 1.0,
        "debug": False,
    },
    "dose": {"method": "grid", "n_grid": 2000},
    "histograms": {"bin_size": 1},
    "workspace": {"reuse_identical": True, "keep_configs": 5},
    "modes": {
        "default": ["colours", "background", "corners", "measure", "aggregate"],
        "all": [
            "colours", "background", "corners", "measure", "aggregate",
            "channels", "calibrate", "dose", "histograms", "sweep2d", "cloud",
        ],
    },
    "selections": {"all": {}},
}


def _merge(base, over):
    out = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            out[key] = _merge(base[key], value)
        else:
            out[key] = value
    return out


@dataclass(frozen=True)
class Config:
    root: Path
    data: dict

    @property
    def input_dir(self):
        return self.root / self.data["paths"]["input"]

    @property
    def internal_dir(self):
        return self.root / self.data["paths"]["internal"]

    @property
    def output_dir(self):
        return self.root / self.data["paths"]["output"]

    def space_dir(self, space):
        return self.internal_dir / "ColourSpaces" / space

    def section(self, name):
        return self.data.get(name, {})

    def digest(self, *sections):
        """Short hash of the given config sections, used to key artifacts.

        Stages hash only the sections they read, so tweaking one stage's
        parameters does not invalidate another's cached output.
        """
        payload = {name: self.data.get(name, {}) for name in sections}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:8]


def load(project, repo=".", extra=None):
    """Layer defaults <- <repo>/config.toml <- <project>/config.toml <- `extra`.

    Each file only needs the keys it changes. Paths resolve under the project.
    """
    layers = [Path(repo) / "config.toml", Path(project) / "config.toml"]
    if extra is not None:
        layers.append(Path(extra))

    data = DEFAULTS
    for path in layers:
        if path.exists():
            data = _merge(data, tomllib.loads(path.read_text()))
    return Config(Path(project).resolve(), data)
