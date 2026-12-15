"""True-color terminal projection and controls for the whale camera."""

from functools import lru_cache
from math import cos, sin, tau
from random import Random
from time import monotonic

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import Static

from .brand import DOTS, ICE, MINT, MUTED, cropped, model_color, sides, spectrum
from .models import MODEL_NAMES
from .ocean import ORBIT_SECONDS
from .pixels import logo_pixels
from .player import timestamp, waveform
from .preferences import DEFAULT_LOOK

BACKGROUND = "#0b1120"
CANVAS = Style(bgcolor=BACKGROUND)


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


def _surface(width, rows, t, yaw, colors):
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
        (row, x): _spray(
            bits, spectrum(round(32 * x / (width - 1)), brightness[tone], colors)
        )
        for (row, x), (bits, tone) in field.items()
    }


def strips(width, rows, t, yaw, pitch, levels=(), look=DEFAULT_LOOK):
    sea = look.waves and rows >= 10 and width >= 42
    reserve = min(4, rows // 5) if sea else 0
    pixels = _plankton(width, rows, t, yaw) if look.stars else {}
    if sea:
        pixels.update(_surface(width, rows, t, yaw, look.colors))
    pixels.update(logo_pixels(width, rows - reserve, t, yaw, pitch, levels, look))
    lines = []
    for y in range(rows):
        segments = []
        blank = 0
        for x in range(width):
            pixel = pixels.get((y, x))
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


def _caption(width, cinema, paused, playing, colors):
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
        if width >= 80:
            content = content.replace("esc back", "f4 style    esc back")
        segments = [Segment(content, Style(color=MUTED, bgcolor=BACKGROUND))]
    elif width >= 46:
        segments = [
            Segment("╶──   ", Style(color=colors[0], bgcolor=BACKGROUND)),
            Segment("F I S H", Style(color=ICE, bold=True, bgcolor=BACKGROUND)),
            Segment(
                "   A U D I O",
                Style(color=spectrum(16, colors=colors), bold=True, bgcolor=BACKGROUND),
            ),
            Segment("   ──╴", Style(color=colors[-1], bgcolor=BACKGROUND)),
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
    def __init__(self, *, cinema=False, monitor=False, look=DEFAULT_LOOK, **kwargs):
        super().__init__(**kwargs)
        self.cinema = cinema
        self.look = look
        self.monitor = monitor
        self.levels = ()
        self.playing = False
        self.elapsed = 0.0
        self.orbit = 0.0
        self.yaw_offset = 0.0
        self.tilt = 0.0
        self.paused = False
        self.lines = []
        self.frame_size = None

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
        # Draw at paint time, once Textual knows the final layout. Resize events
        # can arrive after the first paint of a newly pushed screen.
        self.frame_size = None
        self.refresh()

    def build_frame(self):
        width, height = self.size
        if not width or not height:
            return
        rows = min(height if self.monitor else height - 1, 34)
        w = min(width, 156)
        self.lines = []
        if rows >= (7 if self.id == "monitor" else 4) and w >= 18:
            phase = self.elapsed * tau / ORBIT_SECONDS
            yaw = (
                (0.62 if self.cinema else 0.36) * sin(phase)
                + self.yaw_offset
                + self.orbit
            )
            pitch = (0.16 if self.cinema else 0.07) * cos(phase) + self.tilt
            self.lines = strips(
                w, rows, self.elapsed, yaw, pitch, self.levels, self.look
            )
        if not self.monitor:
            self.lines.append(
                _caption(w, self.cinema, self.paused, self.playing, self.look.colors)
            )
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
        self.frame_size = self.size

    def render_line(self, y):
        if self.frame_size != self.size:
            self.build_frame()
        if y < len(self.lines):
            return self.lines[y]
        return Strip.blank(self.size.width, CANVAS)


class Cinema(ModalScreen):
    """Temporarily give the camera the whole terminal without consuming input."""

    def __init__(self, home):
        super().__init__()
        self.home = home
        self.view = WhaleView(cinema=True, look=home.look)
        self.bar = Static(id="soundtrack")

    def compose(self) -> ComposeResult:
        yield self.view
        yield self.bar

    def on_mount(self):
        self.view.match_camera(self.home)
        self.track(self.app.active_card)

    def on_resize(self):
        self.track(self.app.active_card)

    def track(self, card):
        bar = self.bar
        playing = bool(card and card.route)
        self.view.levels = card.levels() if playing and not self.view.paused else ()
        if playing != self.view.playing:
            self.view.playing = playing
            self.view.draw()
        bar.display = playing and self.app.size.height >= 14
        if not bar.display:
            return
        take = card.take
        width = min(120, max(1, self.app.size.width * 9 // 10))
        elapsed = card.elapsed
        wave = take.waveform
        length = f" / {timestamp(wave.seconds)}" if wave else ""
        clock = Text(
            timestamp(min(elapsed, wave.seconds) if wave else elapsed) + length,
            style=MINT,
        )
        label = Text("▶ ", style=MINT)
        if take.model:
            label.append(
                MODEL_NAMES[take.model] + "  ", style=f"bold {model_color(take.model)}"
            )
        label.append_text(cropped(take.title, width, ICE))
        content = sides(label, clock, width)
        if wave:
            content.append("\n").append_text(
                waveform(wave, width, elapsed=elapsed, colors=self.view.look.colors)
            )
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
        elif event.key == "f4":
            self.app.action_appearance()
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
