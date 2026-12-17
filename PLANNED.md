# Planned

## Open questions

Choices that change results and should be settled deliberately rather than by
default.

- **Three different exposed-region boundaries are in use.** `measure` takes its
  masks from `masks.stable_bounds` (gradient tolerance), while `channels`,
  `calibrate` and `histograms` use `masks.radii` (line intersection). These are
  genuinely different definitions of where the exposed region ends, so the
  geometry and the colour response are currently measured against different
  edges.
- **Standard deviations are population (ddof=0).** With a handful of replicates
  the sample standard deviation (ddof=1) is the conventional choice for error
  bars. Worth deciding before anything is published.
- **`circle_minus_mask` area is numerically fragile.** The area is the
  difference between the fitted disc and the mask — two nearly equal numbers —
  and `cv2.circle` accepts only an integer radius. A fitted radius of 53.49
  therefore draws a disc of 8809 px while 53.59 draws 9145 px, so a sub-pixel
  change in the fit can nearly double the reported area, and a one-unit change
  anywhere in the colour reference is enough to cause it. Computing the area as
  `pi * r**2 - mask_area`, or supersampling the disc, would remove the
  quantisation — but it changes every area already recorded.
- **No spatial calibration.** Radii, chords and areas are reported in pixels,
  with no DPI recorded anywhere, so they are only comparable within one scan at
  one resolution.
- **Gamma.** The exponential dose model is fitted to gamma-encoded 8-bit sRGB
  rather than to linearised transmittance or optical density. Defensible as an
  empirical model, but it should be a stated choice rather than an accident.

## Known limitations

- **Background detection is a placeholder.** Colours with every channel at or
  above `255 - background.cube_side` are treated as background — a cube cut
  from the white corner. Crude, but close to exact when the background really
  is near-white.
- **Background subtraction matches exact RGB triples.** A colour is removed
  only if that precise value appears in the reference, so near-background
  colours survive while genuine low-dose colours that happen to coincide with
  background are deleted. Low-dose film is nearly white, so the two failure
  modes overlap exactly where the signal is weakest.
- **The saturation filter discards clipped pixels.** Colour extraction keeps a
  pixel only if all three channels are below 255, so a pixel with one clipped
  channel is dropped entirely rather than flagged. This removes the lightest,
  lowest-dose pixels along with the white background, and clipping is never
  reported.
- **Corners are outlier-driven.** `c1` and `c2` are per-channel min/max, so a
  single stray pixel stretches the reference for a whole colour space. A
  percentile would be far more stable.
- **Controls have no dedicated treatment.** Controls are unexposed film at dose
  0, so there is no exposed region to fit a circle to. `measure`, `channels` and
  `histograms` skip them, and `calibrate` takes them in through a
  count-weighted mean instead of the mask pipeline, but they have no analysis
  mode of their own.

## Planned features

- **Full-scan input.** Accept an uncut scan plus a CSV describing conditions
  and doses, and split it automatically into `Internal/Splits/`. Everything
  downstream already reads from `Internal/`, so this drops in without touching
  analysis code.
- **Background derived from the images.** The background is not a scanner-white
  patch: it is the pixels produced by imprecision in cutting the films into
  circles and by the scanner's anti-aliasing along those edges. Detecting it
  from the films themselves would replace both the white-corner placeholder and
  the `Input/<condition>/background/` override.
- **A control analysis mode** — colour statistics and zero-dose reference
  behaviour, rather than routing controls through the geometry pipeline.
- **`keep_configs` pruning.** The config key exists but nothing prunes old
  `Output/<config>/` trees yet; `clean` wipes everything or nothing.
- **Artifact-level prerequisite checks.** `REQUIRES` validates the order of
  explicitly requested stages, but not that an earlier run left the outputs a
  stage depends on.

## Design notes

Deliberate behaviour that is easy to mistake for an oversight.

- **Analysis modules are kept faithful; additions get their own files.**
  `masks`, `circles`, `calibration`, `dose`, `histograms`, `sweep2d`, `plots`,
  `colour` and `aggregate` hold the analysis as originally written, with only
  mechanical changes (arrays instead of paths, dead code removed). Anything
  new — `background.white_corner`, `render.draw`, the I/O in `formats`, the
  infrastructure in `config`/`manifest`/`cache`/`projects`/`stages`/`ui` —
  lives apart, so the science can be reviewed without reading the plumbing.

- **`colours`, `background`, `corners` and `calibrate` ignore the selection.**
  They produce the references everything else is measured against, so they run
  over the full dataset and do not move when a subset is analysed.
- **Corners live in the colour file's header.** `c1`, `c2` and `padding` are
  `# key=value` lines in `colours_nobg.txt` rather than a separate artifact.
- **`sweep.flat_threshold` is relative.** Curve ends are trimmed where
  consecutive counts differ by less than a fraction of the maximum count, so
  the cut scales with image size instead of assuming one.
- **Figures are self-contained HTML.** This keeps Plotly's static-export engine,
  and its Chrome dependency, out of the requirements entirely.
- **Output stems are `<scheme>_<replicate>`.** Dose directories sharing a total
  (`2x50` and `100`) group together, so the scheme has to stay in the filename
  to keep replicates distinct.
