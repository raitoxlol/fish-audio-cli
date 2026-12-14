"""A swimming whale in world space. Each terminal cell holds two square pixels."""

from functools import lru_cache
from math import cos, sin, tau

import numpy as np

ORBIT_SECONDS = 26

# x runs from nose to tail, y points up, z spans the two flippers.
# Stations define x, spine height, vertical radius and lateral radius.
BODY = [
    (-2.38, 0.00, 0, 0),
    (-2.35, 0.01, 0.23, 0.29),
    (-2.23, 0.04, 0.47, 0.57),
    (-1.96, 0.06, 0.73, 0.82),
    (-1.56, 0.08, 0.90, 0.97),
    (-1.02, 0.09, 0.98, 1.02),
    (-0.47, 0.07, 0.95, 0.94),
    (0.10, 0.01, 0.80, 0.78),
    (0.62, -0.07, 0.59, 0.55),
    (1.12, -0.11, 0.38, 0.32),
    (1.53, -0.07, 0.23, 0.20),
    (1.88, 0.08, 0.16, 0.14),
    (2.18, 0.36, 0.13, 0.13),
    (2.36, 0.53, 0.08, 0.13),
    (2.40, 0.57, 0, 0),
]
# Fins are lofted along their span. Each row is z, x, y, half chord, thickness.
FLUKES = [
    (0, 2.31, 0.51, 0.22, 0.11),
    (0.17, 2.39, 0.55, 0.31, 0.11),
    (0.42, 2.46, 0.63, 0.37, 0.10),
    (0.70, 2.55, 0.72, 0.32, 0.085),
    (0.99, 2.73, 0.81, 0.20, 0.06),
    (1.21, 2.94, 0.89, 0.085, 0.038),
    (1.34, 3.10, 0.94, 0, 0),
]
FLIPPERS = [
    (0.58, -0.52, -0.25, 0.34, 0.13),
    (0.88, -0.46, -0.32, 0.38, 0.16),
    (1.15, -0.29, -0.49, 0.36, 0.135),
    (1.42, -0.04, -0.66, 0.30, 0.115),
    (1.65, 0.28, -0.81, 0.22, 0.095),
    (1.82, 0.61, -0.88, 0.13, 0.063),
    (1.88, 0.84, -0.89, 0, 0),
]


def _rings(stations, count, sides):
    # Centred cubic interpolation avoids ridges in the moving specular highlights.
    points = np.asarray(stations, dtype=np.float32)
    u = np.linspace(0, len(points) - 1, count, dtype=np.float32)
    i = np.minimum(u.astype(int), len(points) - 2)
    t = (u - i)[:, None].astype(np.float32)
    m = np.gradient(points, axis=0)
    curve = (1 - t) ** 2 * ((1 + 2 * t) * points[i] + t * m[i]) + t**2 * (
        (3 - 2 * t) * points[i + 1] + (t - 1) * m[i + 1]
    )
    angle = np.arange(sides, dtype=np.float32) * (2 * np.pi / sides)
    return (*curve.T[:, :, None], np.cos(angle), np.sin(angle))


def _surface(x, y, z, radial, albedo):
    p = np.stack(np.broadcast_arrays(x, y, z), axis=-1)
    normals = np.cross(
        np.gradient(p, axis=0), np.roll(p, -1, axis=1) - np.roll(p, 1, axis=1)
    )
    normals *= np.where((normals * radial).sum(axis=-1, keepdims=True) < 0, -1, 1)
    normals /= np.maximum(1e-9, np.linalg.norm(normals, axis=-1, keepdims=True))
    return np.concatenate((p, normals, albedo), axis=-1).reshape(-1, 9)


def _paint(mask, base, color):
    base[mask] = color


@lru_cache(maxsize=2)
def mesh(blink=False):
    x, cy, h, w, c, s = _rings(BODY, 206, 148)
    y, z = cy + h * c, w * s
    color = np.empty((*y.shape, 3), dtype=np.float32)
    color[:] = [45, 147, 239]
    # A curving smile separates the cream throat from the blue mantle.
    jaw = (
        -0.39
        + 0.21 * np.exp(-(((x + 1.95) / 0.25) ** 2))
        - 0.42 * np.maximum(0, x + 0.42)
    )
    chin = np.where(
        x < -1.94, y - (-0.21 + 0.27 * ((x + 2.38) / 0.44) ** 2), h * (c - jaw)
    )
    _paint(chin < 0, color, [221, 253, 255])
    _paint((x < -1.94) & (abs(chin) < 0.044), color, [7, 25, 63])
    _paint((x < 0.6) & (chin < -0.04) & (np.cos(z * 30) > 0.62), color, [173, 227, 244])
    # A scattering of pale freckles on the flanks.
    for px, py, r in [
        (-0.73, 0.50, 0.06),
        (-0.56, 0.58, 0.04),
        (-0.48, 0.44, 0.05),
        (0.42, 0.31, 0.065),
        (0.65, 0.21, 0.045),
        (0.8, 0.27, 0.035),
    ]:
        _paint((x - px) ** 2 + (y - py) ** 2 < r * r, color, [135, 233, 255])
    _paint(
        ((x + 1.40) / 0.16) ** 2 + ((y + 0.14) / 0.067) ** 2 < 1, color, [255, 151, 174]
    )
    eye = (x + 1.64) ** 2 + (y - 0.085) ** 2
    _paint(eye < 0.19**2, color, [82, 190, 245])
    _paint(eye < 0.158**2, color, [4, 13, 40])
    _paint((x + 1.685) ** 2 + (y - 0.145) ** 2 < 0.074**2, color, [255, 255, 255])
    if blink:
        _paint(eye < 0.19**2, color, [45, 147, 239])
        _paint(
            (eye < 0.16**2) & (abs(y - 0.025 - 2.9 * (x + 1.64) ** 2) < 0.035),
            color,
            [4, 13, 40],
        )
    parts = [_surface(x, y, z, np.stack([np.zeros_like(y), h * c, z], axis=-1), color)]
    for fins in (FLIPPERS, FLUKES):
        span, cx, cy, chord, thickness, c, s = _rings(fins, 70, 48)
        dx, dy = chord * c, thickness * s
        color = np.empty((*dx.shape, 3), dtype=np.float32)
        color[:] = [40, 129, 232]
        _paint(np.broadcast_to(s < -0.45, dx.shape), color, [158, 221, 247])
        _paint(np.broadcast_to(c < -0.86, dx.shape), color, [100, 218, 252])
        for side in (-1, 1):
            parts.append(
                _surface(
                    cx + dx,
                    cy + dy,
                    side * span,
                    np.stack([dx, dy, np.zeros_like(dx)], axis=-1),
                    color,
                )
            )
    return np.ascontiguousarray(np.concatenate(parts).T)


def _swim(seconds):
    x, y, z, nx, ny, nz, r, g, b = mesh(3.7 < seconds % (ORBIT_SECONDS / 5) < 3.88)
    # The stroke travels backwards down the spine. The flukes pitch as it passes.
    rear = np.clip((x - 0.15) / 2.1, 0, 1)
    stroke = seconds * (8 * tau / ORBIT_SECONDS)
    beat = stroke - x * 0.86
    lift = 0.46 * rear**2 * np.sin(beat)
    slope = 0.44 * rear * np.sin(beat) - 0.40 * rear**2 * np.cos(beat)
    flap = 0.16 * sin(stroke + 0.55)
    y = y + lift + flap * np.maximum(abs(z) - 0.86, 0) * (x < 1) + 0.055 * sin(stroke)
    nx = nx - ny * slope
    nz = nz - ny * flap * np.sign(z) * (abs(z) > 0.86) * (x < 1)
    length = np.sqrt(nx * nx + ny * ny + nz * nz + 1e-9)
    return x, y, z, nx / length, ny / length, nz / length, r, g, b


def _shade(nx, ny, nz, view, r, g, b):
    vx, vy, vz = view
    facing = np.clip(nx * vx + ny * vy + nz * vz, 0, 1)
    sun = np.maximum(0, ny * 0.84 - nx * 0.46 + nz * 0.27)
    fill = 0.54 + 0.54 * sun + 0.13 * facing + 0.19 * (r > 150)
    rim = (1 - facing) ** 3
    gloss = np.maximum(0, 2 * sun * facing - (-0.46 * vx + 0.84 * vy + 0.27 * vz)) ** 16
    gloss = np.minimum(1, gloss) * 0.53
    # Keep the eyes dark and give the silhouette a cool edge light.
    lit = b > 50
    return np.stack(
        [
            r * fill + lit * (gloss * 180 + rim * 47),
            g * fill + lit * (gloss * 193 + rim * 119),
            b * (fill + 0.16) + lit * (gloss * 180 + rim * 135),
        ],
        axis=-1,
    ).clip(0, 255)


def render(width, height, seconds=0.0, yaw=0.49, pitch=0.21):
    """Project a dense surface cloud into a 2x supersampled depth buffer."""
    x, y, z, nx, ny, nz, r, g, b = _swim(seconds)
    ca, sa, cp, sp = cos(yaw), sin(yaw), cos(pitch), sin(pitch)
    view = (-sa * cp, sp, ca * cp)
    # Track the head on the end views, pulling back for the broadside.
    x = x + 0.57 * sa * sa - 0.13 * ca * ca
    depth = -sa * x + ca * z
    horizontal = ca * x + sa * z
    vertical = cp * y - sp * depth
    depth = depth * cp + sp * y
    perspective = 8 / (8 - depth)
    horizontal *= perspective
    vertical *= perspective
    left, right = horizontal.min(), horizontal.max()
    bottom, top = vertical.min(), vertical.max()
    # Follow the silhouette smoothly, leaving room for the nearest fin.
    scale = 2 * min(
        (width - 2) / max(4.6, right - left + 0.48),
        (height - 2) / max(3.10, top - bottom + 0.38),
    )
    ix = (width + (horizontal - (left + right) * 0.5) * scale).astype(np.int32)
    iy = (height - (vertical - (top + bottom) * 0.5) * scale).astype(np.int32)
    valid = (ix >= 0) & (ix < 2 * width) & (iy >= 0) & (iy < 2 * height)
    # Pack depth and vertex ID; the nearest surface wins at every sample.
    index = iy * (2 * width) + ix
    ranks = ((depth + 5) * 4096).astype(np.int64) * len(depth) + np.arange(len(depth))
    buffer = np.zeros(4 * height * width, dtype=np.int64)
    np.maximum.at(buffer, index[valid], ranks[valid])
    grid = buffer.reshape(2 * height, 2 * width)
    # A sample covers a small footprint. Near vertices must cover the back
    # surface too, or the far side shines through as the camera moves closer.
    radius = 2 if width >= 120 and height >= 54 else 1
    for axis in (0, 1):
        before = grid.copy()
        for step in range(1, radius + 1):
            np.maximum(grid, np.roll(before, step, axis), out=grid)
            np.maximum(grid, np.roll(before, -step, axis), out=grid)
    indices = buffer % len(depth)
    rgb = _shade(
        nx[indices], ny[indices], nz[indices], view, r[indices], g[indices], b[indices]
    )
    rgb[buffer == 0] = (11, 17, 32)
    return rgb.reshape(height, 2, width, 2, 3).mean(axis=(1, 3)).astype(np.uint8)
