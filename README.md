# rcf-analysis

Analysis pipeline for radiochromic film (RCF) dosimetry scans: extracts the
colour distribution of each film, derives a colour reference per condition,
builds spherical masks in RGB space to isolate the exposed region, and measures
its geometry and colour response across a dose series.

> **Status: all stages implemented.** `default` gives the quantitative chain,
> `all` adds calibration, dose reconstruction and figures. See
> [PLANNED.md](PLANNED.md) for what is deliberately still open.

## Install

Python 3.11+ (uses `tomllib`). Four dependencies: `numpy`, `opencv-python`,
`scipy`, `plotly`.

```bash
pip install .
```

This installs two commands, `rcf` and `rcf-ui`. Use `pip install -e .` if you
want to edit the code, and `pip install ".[matplotlib]"` for the optional
matplotlib version of the circle-and-chords figure. From a checkout,
`python main.py` behaves exactly like `rcf` without installing anything.

## Input layout

A project's `Input/` is a tree of already-split film images:

```
Projects/<name>/Input/
  yellow/
    background/  whites.png
    0/      C3.png  C4.png  C5.png  C6.png
    50/     1.png   2.png   3.png
    100/    1.png   2.png   3.png
    150/    1.png   2.png   3.png
    2x50/   1.png   2.png   3.png
    3x50/   1.png   2.png   3.png
  blue/
    ...
```

- **Condition** — the first level. An experimental arm with its own dose
  series. Name it whatever you like.
- **Dose** — the second level. Either a plain total (`150`) or a fractionation
  scheme (`3x50`, meaning three fractions of fifty, total 150). Use `0` for
  unexposed controls; they are ordinary images at zero dose, not a special case.
- **Replicate** — the filename. Repeat exposures at the same condition and dose.
  These are what the reported standard deviations are computed over.
- **`background/`** — optional, and an interim measure. A reserved directory
  holding a reference image whose colours are subtracted from the pooled
  counts. The background is really the pixels left by imprecision in cutting
  the films into circles and by the scanner's anti-aliasing along those edges,
  so it should be derived from the images rather than supplied by hand — see
  [PLANNED.md](PLANNED.md). Until then the stage also reads a hand-placed
  `Internal/ColourSpaces/<space>/background.txt`, and passes the colours
  through unchanged with a warning if it finds neither.

Controls and background references belong to a film type, not to the scan as a
whole — the yellow stock's unexposed films are not the blue stock's.

Nothing outside `Input/` needs to be prepared by hand. `Input/` is read once,
normalised into `Internal/`, and never touched again — so if you change it, the
run stops and asks you to reset rather than mixing old intermediates with new
images.

### Conditions and colour spaces

`colours` and `corners` run **once per colour space over the full dataset**, so
the colour reference does not shift when you analyse a subset.

By default each condition is its own colour space. Set
`colour_space.mode = "shared"` and conditions sharing a leading name segment
pool their colours instead — `y_s` and `y_m` both resolve to space `y`:

```
Input/y_s/100/…   Input/y_s/150/…      # yellow, single exposure
Input/y_m/1x50/…  Input/y_m/3x50/…     # yellow, fractionated
```

That keeps `(y_s, 150)` and `(y_m, 150)` as distinct result groups while
measuring both against one colour reference. Conditions in *different* spaces
are not measured against the same scale, so don't compare their numbers
directly.

## Projects

Everything lives in a project: `Projects/<name>/` with its own `Input/`,
`Internal/`, `Output/` and `config.toml`. Several datasets coexist without
clearing each other. Like git, `rcf` works on the directory you run it from:
`Projects/` and the optional `config.toml` are looked up there.

```bash
rcf new mydata        # creates Projects/mydata/Input/ and a config stub
rcf projects          # lists them
rcf clean -p mydata   # wipes Internal/ and Output/, keeps Input/
rcf delete mydata
```

Config layers as **defaults ← `config.toml` ← `Projects/<name>/config.toml`**,
so a project only needs the keys it changes. `--config FILE` adds one more
layer on top for ad-hoc runs.

The first run stamps `Input/`'s digest into `Internal/`. If `Input/` changes
afterwards the run stops rather than mixing stale intermediates with new
images; `--reset` clears `Internal/` and `Output/` and starts over.

## Running

```bash
rcf check -p mydata
```

```bash
rcf -p mydata
```

Bare `rcf` runs the `default` mode on the `default` project. Modes are named
stage lists in the config, so `all` runs everything and you can define your own.
You can also name stages explicitly:

```bash
rcf colours background corners -p mydata
```

Flags: `--project/-p`, `--selection/-s`, `--config`, `--show` (also open
figures in a browser), `--force` (recompute even when artifacts are current),
`--reset`, `--yes/-y` (skip confirmations).

## UI

```bash
rcf-ui
```

Same as `rcf ui`. Starts a local server on `127.0.0.1:8765` and opens it in your browser. Five
panels: **Projects** (create, select, clean, delete), **Input** (the parsed
manifest, and a directory browser to import a dataset from anywhere on disk),
**Config** (edit the project's `config.toml`, TOML-validated on save, with the
effective merged config alongside), **Run** (pick a mode or stages and a
selection; runs are `rcf` subprocesses with their output streamed live),
and **Results** (browse `Output/` — figures render in place, CSVs as tables,
overlays as images). No dependencies beyond the four above; the server is the
standard library's.

## Stages

| Stage | Runs over | Produces |
|---|---|---|
| `check` | full dataset | prints the discovered manifest; no artifacts |
| `colours` | full dataset | per-space colour counts pooled across every image |
| `background` | full dataset | colour counts with the background reference subtracted |
| `corners` | full dataset | the `c1`/`c2` colour reference, in the colour file's header |
| `measure` | selection | per-image circle, chords and area |
| `aggregate` | selection | mean/std per `(condition, dose)` group |
| `channels` | selection | per-group mean RGB inside the exposed region |
| `calibrate` | full dataset | colour↔dose model per space, plus a response figure |
| `dose` | selection | per-pixel dose surface |
| `histograms` | selection | channel histograms with Gaussian fits |
| `sweep2d` | selection | count against both colour-window bounds |
| `cloud` | full dataset | 3D RGB scatter of the colour distribution |

`colours`, `background`, `corners` and `calibrate` deliberately ignore the
selection. They produce the references everything else is measured against, so
they must not move when you analyse a subset.

Figures are written as self-contained interactive HTML. That keeps Plotly's
static-export engine — and its Chrome dependency — out of the picture entirely.
`--show` opens them in a browser as well.

Three boundary definitions are in play, and they are not variants of one
number: `circle_minus_mask` and `xor` fit their circle to the lower and upper
mask respectively, while `channels`, `calibrate` and `histograms` use a third —
the line-intersection radius from `masks.radii` rather than the
gradient-tolerance bounds from `masks.stable_bounds`. See
[PLANNED.md](PLANNED.md).

## Layout

```
Projects/<name>/
  config.toml               this project's overrides
  Input/                    your images, read once
  Internal/
    input.digest            identity of Input/ when Internal/ was built
    ColourSpaces/<space>/   colours.txt, colours_nobg.txt,
                            background.txt, model.json
    Cache/                  sweeps keyed on (image, c1, c2, n)
  Output/<config>/<selection>/
  measure/<method>/<condition>/<dose>/<stem>.json + .png
  measure/<method>/aggregate.csv
  channels/channels.csv
  calibrate/<space>.html
  dose/<condition>/<dose>/<stem>.html
  histograms/<condition>/<dose>.json + .html
  sweep2d/<condition>/<dose>/<stem>.html
  cloud/<space>.html
```

`<stem>` is `<scheme>_<replicate>` — `3x50_1` rather than `1` — because merging
dose directories means `2x50/1.png` and `100/1.png` are both dose 100 replicate
1, and would otherwise overwrite each other.

Colour files are `r,g,b,count` with `# key=value` provenance headers. The
`corners` stage writes `c1`, `c2` and `padding` into `colours_nobg.txt`'s
header rather than a separate file.

`<config>` is a hash of the config sections the measurement chain reads, so
different parameter settings produce parallel output trees rather than
overwriting each other.

`Internal/` and `Output/` are keyed by a hash of the config sections each stage
actually reads, so changing one stage's parameters doesn't invalidate another's
work, and every artifact records what produced it.

## Configuration

Copy `config.example.toml` to `config.toml`. Every key is documented there and
has a default, so you only need to write what you change.

Two parameters are worth understanding because they change results:
`corners.padding` (how far the colour bounding box is grown, in RGB units) and
`sweep.n` (radius steps). Both feed the colour reference, so changing either
moves every measurement downstream.

## Methods

`measure` fits its circle to different masks depending on the method:
`circle_minus_mask` uses the lower mask, `xor` uses the upper. They are not two
views of the same number. `circle_minus_mask` is the default and the more
accurate of the two.

## Licence

BSD-3-Clause — see [LICENSE](LICENSE). If you use this in published work,
citation details are in [CITATION.cff](CITATION.cff).
