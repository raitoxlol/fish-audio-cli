"""True-color terminal projection and controls for the whale camera."""

from functools import lru_cache
from math import cos, sin, tau
from random import Random
from time import monotonic

import numpy as np
from rich.color import Color
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import Static

from .brand import DOTS, ICE, IRIS, MINT, MUTED, SKY, cropped, sides, spectrum
from .ocean import ORBIT_SECONDS, WATER, render
from .player import timestamp, waveform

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


@lru_cache(maxsize=4096)
def _spray(bits, color):
    return Segment(chr(0x2800 + bits), Style(color=color, bgcolor=BACKGROUND))


def _surface(width, rows, t, yaw):
    """Trace five gently intersecting swells beneath the mark, at 2×4 dots per cell."""
    brightness = (0.40, 0.55, 0.84, 0.49, 0.28)
    field = {}
    for col in range(2 * width):
        x = col / (2 * width) * 2 - 1
        edge = abs(x) ** 2
        # The crest rises toward the edges, leaving a quiet centre.
        for layer in range(len(brightness)):
            phase = x * 6 + layer * 0.52 + yaw * 0.4
            swing = sin(phase + t * 0.62) + 0.48 * cos(x * 11 - t * 0.8 + layer * 0.7)
            height = (
                4 * rows - 9 + (layer - 2) * 1.7 - 7 * edge + swing * (1.5 + 5 * edge)
            )
            y = min(4 * rows - 1, max(0, int(height)))
            key = (y // 4, col // 2)
            old, tone = field.get(key, (0, 4))
            field[key] = (
                old | DOTS[col % 2][y % 4],
                min((tone, layer), key=lambda n: abs(n - 2)),
            )
    return {
        (row, x): _spray(bits, spectrum(round(32 * x / (width - 1)), brightness[tone]))
        for (row, x), (bits, tone) in field.items()
    }


def _fine_strips(width, rows, t, yaw, pitch, levels):
    """Keep gaps between strokes legible in a small terminal using eight dots per cell."""
    image = render(2 * width, 4 * rows, t, yaw, pitch, levels)
    cells = image.max(axis=-1).reshape(rows, 4, width, 2)
    dots = np.array(DOTS).T[:, None, :]
    masks = ((cells > 100) * dots).sum(axis=(1, 3)).tolist()
    blank = Segment(" ", CANVAS)
    return [
        Strip(
            [
                _spray(mask, spectrum(round(x * 32 / (width - 1)))) if mask else blank
                for x, mask in enumerate(line)
            ],
            width,
        )
        for line in masks
    ]


def strips(width, rows, t, yaw, pitch, levels=()):
    if width < 42 or rows < 8:
        return _fine_strips(width, rows, t, yaw, pitch, levels)
    sea = rows >= 10 and width >= 42
    reserve = min(4, rows // 5) if sea else 0
    image = render(width, 2 * (rows - reserve), t, yaw, pitch, levels)
    # Quantize only after antialiasing. Index zero means open water.
    r, g, b = (image.astype(np.uint16) >> 3).transpose(2, 0, 1)
    codes = (r << 10) | (g << 5) | b
    codes[(image == WATER).all(axis=2)] = 0
    dust = _plankton(width, rows, t, yaw)
    if sea:
        dust.update(_surface(width, rows, t, yaw))
    lines = []
    pixels = codes.tolist() + [[0] * width] * (reserve * 2)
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


def _caption(width, cinema, paused, playing):
    if cinema:
        label = "space play" if paused else "space pause"
        play = "ctrl+p stop" if playing else "ctrl+p replay"
        content = (
            f"← → orbit    ↑ ↓ tilt    {label}    {play}    esc back"
            if width >= 66
            else f"←→ ↑↓   {play}   esc"
            if width >= 29
            else "← → ↑ ↓    esc back"
        )
        segments = [Segment(content, Style(color=MUTED, bgcolor=BACKGROUND))]
    elif width >= 46:
        segments = [
            Segment("╶──   ", Style(color=MINT, bgcolor=BACKGROUND)),
            Segment("F I S H", Style(color=ICE, bold=True, bgcolor=BACKGROUND)),
            Segment("   A U D I O", Style(color=SKY, bold=True, bgcolor=BACKGROUND)),
            Segment("   ──╴", Style(color=IRIS, bgcolor=BACKGROUND)),
        ]
    else:
        segments = [
            Segment("Fish Audio", Style(color=ICE, bold=True, bgcolor=BACKGROUND))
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
    def __init__(self, *, cinema=False, monitor=False, **kwargs):
        super().__init__(**kwargs)
        self.cinema = cinema
        self.monitor = monitor
        self.levels = ()
        self.playing = False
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
        rows = min(height if self.monitor else height - 1, 34)
        w = min(width, 156)
        self.lines = []
        if rows >= (7 if self.monitor else 4) and w >= 18:
            phase = self.elapsed * tau / ORBIT_SECONDS
            yaw = 0.62 * sin(phase) + self.yaw_offset + self.orbit
            pitch = 0.16 * cos(phase) + self.tilt
            self.lines = strips(w, rows, self.elapsed, yaw, pitch, self.levels)
        if not self.monitor:
            self.lines.append(_caption(w, self.cinema, self.paused, self.playing))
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
        self.bar = Static(id="soundtrack")

    def compose(self) -> ComposeResult:
        yield self.view
        yield self.bar

    def on_mount(self):
        self.view.match_camera(self.home)

    def track(self, card):
        bar = self.bar
        playing = bool(card and card.route)
        self.view.levels = card.levels() if playing and not self.view.paused else ()
        if playing != self.view.playing:
            self.view.playing = playing
            self.view.draw()
        bar.display = playing and self.size.height >= 14
        if not bar.display:
            return
        take = card.take
        width = max(1, bar.content_size.width)
        elapsed = card.elapsed
        wave = take.waveform
        length = f" / {timestamp(wave.seconds)}" if wave else ""
        clock = Text(
            timestamp(min(elapsed, wave.seconds) if wave else elapsed) + length,
            style=MINT,
        )
        label = cropped("▶ " + take.title, width, ICE)
        content = sides(label, clock, width)
        if wave:
            content.append("\n").append_text(waveform(wave, width, elapsed=elapsed))
        bar.update(content)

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
        elif event.key == "ctrl+p":
            self.app.action_replay()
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
