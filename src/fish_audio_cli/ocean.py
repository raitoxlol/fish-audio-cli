"""Render the Fish Audio waveform as a group of polished 3D capsules."""

from math import cos, sin, tau

import numpy as np

from .brand import gradient
from .preferences import PALETTES

ORBIT_SECONDS = 16
WATER = (11, 17, 32)
SAMPLES = 4

# Centre x, top and bottom of the 16-unit strokes in the 512-unit mark.
# Reference: https://fish.audio/ navigation icon. The two levels are separate
# solids, so the negative space of the tail and belly survives a camera turn.
UPPER = (
    (46, 200, 219),
    (79, 203, 233),
    (112, 198, 276),
    (145, 192, 212),
    (145, 245, 304),
    (177, 235, 336),
    (209, 222, 325),
    (241, 204, 320),
    (273, 190, 310),
    (305, 182, 289),
    (337, 177, 265),
    (369, 175, 262),
    (401, 178, 254),
    (433, 185, 245),
    (465, 204, 242),
)
LOWER = (
    (305, 299, 321),
    (337, 276, 322),
    (369, 271, 322),
    (401, 264, 316),
    (433, 257, 304),
    (465, 250, 277),
)


def _capsule(x, y, depth, top, bottom, angle, lower, shine, color):
    """Intersect parallel view rays with a cylinder and its spherical caps."""
    cp, sp = cos(angle), sin(angle)
    # Screen space offsets from the centre line. At each x the section is
    # a stadium with projected radius r. Trace the near face of that section.
    radius2 = 64 - x * x
    radius = np.sqrt(np.maximum(0, radius2))
    axis = np.clip((y + sp * radius) / cp, bottom, top)
    dy = y - axis * cp
    inside = radius2 - dy * dy
    dz = np.sqrt(np.maximum(0, inside))
    z = depth + axis * sp + dz
    nx, ny, nz = x / 8, dy / 8, dz / 8
    key = np.maximum(0, -0.56 * nx + 0.48 * ny + 0.67 * nz)
    spec = np.maximum(0, -0.42 * nx + 0.3 * ny + 0.85 * nz) ** 18
    rim = (1 - nz) ** 2
    # Keep the underside distinct from the upper strokes, even for custom colors.
    brightness = (0.60 + 0.40 * key + 0.10 * shine) * (0.66 if lower else 1)
    highlight = spec * (54 if lower else 86) + rim * 42
    rgb = np.stack([brightness * channel + highlight for channel in color], axis=-1)
    return inside >= 0, z, rgb


def raster(width, height, seconds, yaw, pitch, levels, colors):
    """Perspective per stroke, depth-tested at four samples per pixel axis."""
    samples = SAMPLES
    h, w = height * samples, width * samples
    # Allow for the closest bar growing under perspective. Keep the
    # framing stable when the camera passes through the head-on view.
    depth_factor = abs(sin(yaw) * cos(pitch))
    span = 183 + abs(sin(yaw) * sin(pitch)) * 423 + 42 * depth_factor
    scale = samples * max(0.01, min((width - 4) / 497, (height - 3) / span))
    image = np.full((h, w, 3), WATER, dtype=np.float32)
    zbuffer = np.full((h, w), -np.inf, dtype=np.float32)
    y = (h / 2 - np.arange(h, dtype=np.float32)[:, None] - 0.5) / scale
    phase = seconds * tau / ORBIT_SECONDS
    for group in (UPPER, LOWER):
        for cx, top, bottom in group:
            x = cx - 255.5
            # A shallow travelling wave passes from the head toward the tail.
            rise = sin(phase * 3 + x * 0.015) * (2.5 - 0.007 * x)
            # Each column picks up the voice slightly after its neighbour.
            level = levels[round((cx - 46) / 32)] if levels else 0
            rise += 5 * level
            u = x * cos(yaw)
            v = x * sin(yaw) * sin(pitch)
            depth = -x * sin(yaw) * cos(pitch)
            zoom = 995 / (995 - depth)
            # Keep the midpoint of the projected outer strokes on the optical axis.
            bias = -cos(yaw) * sin(yaw) * cos(pitch) * 210**2 / 995
            u = u * zoom - bias
            start = max(0, int(w / 2 + (u - 8 * zoom) * scale))
            end = min(w, int(w / 2 + (u + 8 * zoom) * scale) + 1)
            if start >= end:
                continue
            dx = (np.arange(start, end, dtype=np.float32) + 0.5 - w / 2) / scale - u
            inside, z, rgb = _capsule(
                dx / zoom,
                y / zoom - v,
                depth,
                255.5 - top - 8 + rise,
                255.5 - bottom + 8 + rise,
                pitch,
                group is LOWER,
                cos(phase * 2 + x * 0.014) + 4 * level,
                gradient(colors, (cx - 46) / 419),
            )
            region = zbuffer[:, start:end]
            visible = inside & (z > region)
            region[visible] = z[visible]
            image[:, start:end][visible] = rgb[visible]
    return image.clip(0, 255).astype(np.uint8), np.isfinite(zbuffer)


def render(
    width,
    height,
    seconds=0.0,
    yaw=0.0,
    pitch=0.10,
    levels=(),
    colors=PALETTES["Lagoon"],
):
    """Downsample the full projection for the softer glass finish."""
    image, _ = raster(width, height, seconds, yaw, pitch, levels, colors)
    return (
        image.reshape(height, SAMPLES, width, SAMPLES, 3)
        .mean(axis=(1, 3))
        .round()
        .astype(np.uint8)
    )
