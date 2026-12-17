import cv2


def draw(image, centre, radius, min_chord=None, max_chord=None, circle_colour=(0, 0, 0),
         min_colour=(0, 165, 255), max_colour=(255, 0, 255), thickness=2):
    """Draw the fitted circle and both chords over a BGR image with OpenCV.

    Dependency-free alternative to `circles.plot_analysis`, used for the
    overlay PNGs so matplotlib stays optional.
    """
    out = image.copy()
    cv2.circle(out, (round(centre[0]), round(centre[1])), round(radius), circle_colour, thickness)
    cv2.circle(out, (round(centre[0]), round(centre[1])), 3, circle_colour, -1)

    for chord, colour in ((min_chord, min_colour), (max_chord, max_colour)):
        if chord is not None:
            (x1, y1), (x2, y2) = chord["endpoints"]
            cv2.line(out, (round(x1), round(y1)), (round(x2), round(y2)), colour, thickness)

    return out
