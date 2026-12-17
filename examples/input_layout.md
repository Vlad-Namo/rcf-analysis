# Mapping an existing dataset onto the input layout

A worked example, using a scan with two film types (a yellow-to-teal stock and
a blue stock), each exposed at single and fractionated schemes, plus unexposed
controls.

## Merged arms — one condition per film type

The simplest arrangement. Dose directories are named for the exposure they
carry; anything matching `NxM` resolves to `N×M`, so `2x50` and `100` both land
in the dose-100 group.

```
Input/
  yellow/
    background/  whites.png                    unexposed scanner reference
    0/      C3.png  C4.png  C5.png  C6.png     unexposed controls
    1x50/   1.png   2.png   3.png
    50/     50N1.png  50N2.png                 same dose, different sheet
    2x50/   1.png   2.png   3.png
    100/    1.png   2.png   3.png
    3x50/   1.png   2.png   3.png
    150/    1.png   2.png   3.png
  blue/
    background/  whites.png
    0/      C1.png  C2.png
    ...
```

Controls belong to one film type, not to the scan as a whole — the yellow
stock's unexposed films are not the blue stock's. Assign each set to the
condition whose film it is.

Resulting groups: `(yellow, 50)` n=5, `(yellow, 100)` n=6, `(yellow, 150)` n=6.
Fractionated and single exposures at the same total dose are pooled.

Filenames only need to be unique within their own dose directory, so films from
different source sheets can keep whatever names they already have.

## Split arms — sharing a colour space

To keep fractionated and single exposures as separate result groups while still
measuring both against one colour reference, split them into two conditions
with a shared leading name segment and set `colour_space.mode = "shared"`:

```
Input/
  y_m/    1x50/  2x50/  3x50/        yellow, fractionated
  y_s/    50/    100/   150/         yellow, single exposure
  b_m/    ...
  b_s/    ...
```

`y_m` and `y_s` both resolve to colour space `y`, so `colours` and `corners`
pool across them, while `measure` and `aggregate` report `(y_m, 150)` and
`(y_s, 150)` separately.

Controls and the background reference belong to the film type, so put them
under whichever of the two conditions is convenient — under a shared colour
space both are pooled into the same reference either way.
