def white_corner(counts, side=100):
    """Colours inside the cube of edge `side` reaching in from white.

    Placeholder background detection: everything with all three channels at or
    above 255 - side is treated as background. Crude, but close to exact on
    film scans where the background really is near-white. See PLANNED.md for
    what should replace it.
    """
    floor = 255 - side
    return {colour: count for colour, count in counts.items() if min(colour) >= floor}
