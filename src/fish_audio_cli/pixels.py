"""Translate the depth-tested logo to terminal glyphs without a blurred fringe."""

from functools import lru_cache

import numpy as np
from rich.color import Color
from rich.segment import Segment
from rich.style import Style

from .brand import DOTS
from .ocean import SAMPLES, WATER, raster, render

# The projection has four samples across each terminal cell and eight down.
# A bit is 1 when a ray hit the whale. Shape selection is independent of color.
FULL = (1 << (2 * SAMPLES * SAMPLES)) - 1


def _shapes():
    # A bottom or left fraction, and its inverse by swapping foreground/background.
    for depth, char in enumerate("▁▂▃▄▅▆▇", 1):
        bits = (FULL << (32 - 4 * depth)) & FULL
        yield bits, char, False
        yield FULL ^ bits, char, True
    for depth, char in enumerate("▎▌▊", 1):
        bits = ((1 << depth) - 1) * 0x11111111
        yield bits, char, False
        yield FULL ^ bits, char, True
    quadrants = (0x00003333, 0x0000CCCC, 0x33330000, 0xCCCC0000)
    for index, char in enumerate(" ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"):
        yield (
            sum(bits for i, bits in enumerate(quadrants) if index & (1 << i)),
            char,
            False,
        )


SHAPES = tuple(_shapes())


@lru_cache(maxsize=4096)
def _outline(bits):
    """Pick the block covering the most correct samples at this contour."""
    # A fraction sticking out sideways looks like a serif on a rounded tip.
    # Prefer an inset contour to expanding the width of the stroke.
    columns = bits | (bits >> 16)
    columns |= columns >> 8
    columns |= columns >> 4
    bounds = (columns & 15) * 0x11111111

    def error(shape):
        mask = shape[0]
        return (
            (mask ^ bits).bit_count()
            + (mask & ~bits).bit_count()
            + 3 * (mask & ~bounds).bit_count()
        )

    _, char, invert = min(SHAPES, key=error)
    return char, invert


@lru_cache(maxsize=8192)
def _pixel(char, foreground, background=WATER):
    return Segment(
        char,
        Style(color=Color.from_rgb(*foreground), bgcolor=Color.from_rgb(*background)),
    )


def _glass(width, rows, t, yaw, pitch, levels, colors):
    image = render(width, 2 * rows, t, yaw, pitch, levels, colors)
    covered = (image.reshape(rows, 2, width, 3) != WATER).any(axis=(1, 3))
    return {
        (y, x): _pixel(
            "▀", tuple(image[2 * y, x].tolist()), tuple(image[2 * y + 1, x].tolist())
        )
        for y, x in np.argwhere(covered).tolist()
    }


def logo_pixels(width, rows, t, yaw, pitch, levels, look):
    dots = look.finish == "Dots" or width < 42 or rows < 8
    if not dots and look.finish == "Glass":
        return _glass(width, rows, t, yaw, pitch, levels, look.colors)

    image, mask = raster(width, 2 * rows, t, yaw, pitch, levels, look.colors)
    grid = mask.reshape(rows, 8, width, 4).transpose(0, 2, 1, 3)
    y, x = np.nonzero(grid.any(axis=(2, 3)))
    points = grid[y, x]
    pixels = image.reshape(rows, 8, width, 4, 3).transpose(0, 2, 1, 3, 4)[y, x]
    # Average only the lit surface. Water mixing into edge colors produces halos.
    colors = (pixels * points[..., None]).sum(axis=(1, 2)) // points.sum(axis=(1, 2))[
        :, None
    ]
    positions = list(zip(y.tolist(), x.tolist(), strict=True))
    result = {}
    if dots:
        lit = points.reshape(-1, 4, 2, 2, 2).sum(axis=(2, 4)) >= 2
        codes = (lit * np.array(DOTS).T).sum(axis=(1, 2)).tolist()
        for pos, rgb, code in zip(positions, colors.tolist(), codes, strict=True):
            if code:
                result[pos] = _pixel(chr(0x2800 + code), tuple(rgb))
        return result

    codes = (
        np.packbits(points.reshape(-1, 32), axis=1, bitorder="little")
        .view("<u4")
        .ravel()
    )
    # Keep two shades across the curved face even in a single character column.
    halves = pixels[codes == FULL].reshape(-1, 8, 2, 2, 3).sum(axis=(1, 3)) // 16
    interiors = iter(halves.tolist())
    for pos, rgb, bits in zip(positions, colors.tolist(), codes.tolist(), strict=True):
        if bits == FULL:
            left, right = next(interiors)
            result[pos] = _pixel("▌", tuple(left), tuple(right))
        else:
            char, invert = _outline(bits)
            if char != " ":
                result[pos] = (
                    _pixel(char, WATER, tuple(rgb))
                    if invert
                    else _pixel(char, tuple(rgb))
                )
    return result
