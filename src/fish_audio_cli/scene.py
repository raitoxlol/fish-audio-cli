"""True-color terminal projection and controls for the whale camera."""

from functools import lru_cache
from math import cos, sin, tau
from random import Random
from time import monotonic

import numpy as np
from rich.color import Color
from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.strip import Strip
from textual.widget import Widget

from .brand import ICE, MUTED
from .ocean import ORBIT_SECONDS, WATER, render

BACKGROUND = "#0b1120"
CANVAS = Style(bgcolor=BACKGROUND)


@lru_cache(maxsize=4096)
def _color(code):
    if not code:
        return Color.parse(BACKGROUND)
    return Color.from_rgb(
        *(min(255, ((code >> shift) & 31) * 8 + 4) for shift in (10, 5, 0))
    )


@lru_cache(maxsize=8192)
def _pixel(upper, lower):
    return Segment("▀", Style(color=_color(upper), bgcolor=_color(lower)))


def _plankton(width, rows, t, yaw):
    # Two depths of suspended lights. Use a fixed seed so points survive redraws.
    rng = Random(71)
    dust = {}
    for i in range(width * rows // 43):
        x, y, depth = rng.random(), rng.random(), rng.random()
        col = int(
            (x + 0.052 * sin(yaw + x * tau) * (1 + depth) + 0.01 * sin(t * 0.42 + i))
            % 1
            * width
        )
        row = int((y - t * 0.009 * (0.4 + depth)) % 1 * rows)
        pulse = 0.5 + 0.5 * sin(t * 1.4 + i)
        shade = ("#243757", "#314e74", "#3f7497", "#74cfe3")[
            int(pulse * 1.8 + depth * 1.4)
        ]
        glyph = "·" if depth < 0.76 else "∘"
        if i % 13 == 0:
            glyph, shade = "✦", ("#588fae" if pulse < 0.75 else "#ffd499")
        dust[row, col] = Segment(glyph, Style(color=shade, bgcolor=BACKGROUND))
    return dust


def strips(width, rows, t, yaw, pitch):
    image = render(width, 2 * rows, t, yaw, pitch)
    # Quantize only after antialiasing. Index zero means open water.
    r, g, b = (image.astype(np.uint16) >> 3).transpose(2, 0, 1)
    codes = (r << 10) | (g << 5) | b
    codes[(image == WATER).all(axis=2)] = 0
    dust = _plankton(width, rows, t, yaw)
    lines = []
    pixels = codes.tolist()
    for y in range(rows):
        segments = []
        blank = 0
        for x, (a, b) in enumerate(zip(pixels[2 * y], pixels[2 * y + 1], strict=True)):
            pixel = _pixel(a, b) if a or b else dust.get((y, x))
            if pixel is None:
                blank += 1
                continue
            if blank:
                segments.append(Segment(" " * blank, CANVAS))
                blank = 0
            segments.append(pixel)
        if blank:
            segments.append(Segment(" " * blank, CANVAS))
        lines.append(Strip(segments, width))
    return lines


def _caption(width, cinema, paused):
    if cinema:
        label = "space play" if paused else "space pause"
        content = (
            "← → orbit    ↑ ↓ tilt    " + label + "    esc back"
            if width >= 50
            else "← → ↑ ↓    esc back"
        )
        segments = [Segment(content, Style(color=MUTED, bgcolor=BACKGROUND))]
    else:
        segments = [
            Segment(
                "F I S H   A U D I O" if width >= 36 else "Fish Audio",
                Style(color=ICE, bold=True, bgcolor=BACKGROUND),
            )
        ]
    return next(
        iter(
            Strip.align(
                [Strip(segments).crop(0, width)],
                CANVAS,
                width,
                1,
                horizontal="center",
                vertical="middle",
            )
        )
    )


class WhaleView(Widget):
    def __init__(self, *, cinema=False, **kwargs):
        super().__init__(**kwargs)
        self.cinema = cinema
        self.elapsed = 0.0
        self.orbit = 0.0
        self.yaw_offset = 0.0
        self.tilt = 0.0
        self.paused = False
        self.lines = []

    def on_mount(self):
        self.paused = self.app.animation_level != "full"
        self.last = monotonic()
        self.set_interval(1 / 15, self.tick)

    def on_resize(self):
        self.draw()

    def match_camera(self, other):
        self.elapsed = other.elapsed
        self.paused = other.paused
        self.tilt = other.tilt
        self.orbit = other.orbit
        self.yaw_offset = other.yaw_offset
        self.draw()

    def tick(self):
        now = monotonic()
        dt, self.last = now - self.last, now
        if (
            self.paused
            or not self.display
            or not self.screen.is_active
            or self.size.height < 5
        ):
            return
        dt = min(0.15, dt)
        self.elapsed += dt
        if self.cinema:
            self.orbit += dt * tau / ORBIT_SECONDS
        self.draw()

    def draw(self):
        width, height = self.size
        if not width or not height:
            return
        rows = min(height - 1, 34)
        w = min(width, 156)
        self.lines = []
        if rows >= 4 and w >= 18:
            phase = self.elapsed * tau / ORBIT_SECONDS
            yaw = 0.62 * sin(phase) + self.yaw_offset + self.orbit
            pitch = 0.16 * cos(phase) + self.tilt
            self.lines = strips(w, rows, self.elapsed, yaw, pitch)
        self.lines.append(_caption(w, self.cinema, self.paused))
        self.lines = list(
            Strip.align(
                self.lines,
                CANVAS,
                width,
                height,
                horizontal="center",
                vertical="middle",
            )
        )
        self.refresh()

    def render_line(self, y):
        if y < len(self.lines):
            return self.lines[y]
        return Strip.blank(self.size.width, CANVAS)


class Cinema(ModalScreen):
    """Temporarily give the camera the whole terminal without consuming input."""

    def __init__(self, home):
        super().__init__()
        self.home = home
        self.view = WhaleView(cinema=True)

    def compose(self) -> ComposeResult:
        yield self.view

    def on_mount(self):
        self.view.match_camera(self.home)

    def on_key(self, event: events.Key):
        view = self.query_one(WhaleView)
        if event.key in ("escape", "f2"):
            self.home.match_camera(view)
            # Resume the welcome pan facing forward after a full-screen orbit.
            if not view.paused:
                self.home.orbit = 0.0
                self.home.yaw_offset = 0.0
                self.home.tilt = 0.0
                self.home.draw()
            self.dismiss()
            event.stop()
            return
        elif event.key == "space":
            view.paused = not view.paused
        elif event.key in ("left", "right"):
            view.yaw_offset += (1 if event.key == "right" else -1) * tau / 36
        elif event.key in ("up", "down"):
            view.tilt = max(
                -0.85, min(0.85, view.tilt + (0.09 if event.key == "up" else -0.09))
            )
        else:
            return
        event.prevent_default()
        event.stop()
        view.draw()
