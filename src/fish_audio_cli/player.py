"""A recording with a terminal-resolution view of the decoded audio."""

from math import sin
from time import monotonic

from rich.text import Text
from textual.widgets import Static

from .brand import (
    DOTS,
    GOLD,
    ICE,
    MINT,
    MODEL_NAMES,
    MUTED,
    SKY,
    SLATE,
    cropped,
    model_color,
    sides,
    spectrum,
)
from .preferences import DEFAULT_LOOK
from .takes import Take, Waveform


def timestamp(seconds: float) -> str:
    deciseconds = int(seconds * 10)
    return f"{deciseconds // 600}:{deciseconds // 10 % 60:02}.{deciseconds % 10}"


def waveform(
    wave: Waveform, width: int, rows=3, elapsed=None, *, colors=DEFAULT_LOOK.colors
) -> Text:
    """Two peak samples per cell. The unplayed region is a muted continuation."""
    width = max(1, width)
    center = 2 * rows
    peaks = (wave.columns(width * 2) * center).round().astype(int).tolist()
    cursor = (
        None if elapsed is None else min(width - 1, int(width * elapsed / wave.seconds))
    )
    lines = [Text() for _ in range(rows)]
    for x in range(width):
        color = spectrum(
            round(32 * x / max(1, width - 1)),
            0.42 if cursor is not None and x > cursor else 1,
            colors,
        )
        if x == cursor:
            for line in lines:
                line.append("┃", style=GOLD)
            continue
        cells = [0] * rows
        for side in (0, 1):
            amplitude = peaks[x * 2 + side]
            for y in range(center - amplitude, center + amplitude):
                cells[y // 4] |= DOTS[side][y % 4]
        if not any(cells):
            cells[rows // 2] = 2
            color = SLATE
        for line, bits in zip(lines, cells, strict=True):
            line.append(chr(0x2800 + bits) if bits else " ", style=color)
    return Text("\n").join(lines)


def meter(width: int, elapsed: float, colors) -> Text:
    """Activity indicator only. Never pass off a loading animation as audio."""
    line = Text()
    for i in range(width):
        height = round(3.5 + 3.5 * sin(0.58 * i - elapsed * 6) * sin(i / 4 + elapsed))
        line.append(
            "▁▂▃▄▅▆▇█"[height],
            style=spectrum(round(32 * i / max(1, width - 1)), colors=colors),
        )
    return line


def description(take: Take, width: int, badge="") -> Text:
    label = Text()
    if badge:
        label.append(f" {badge} ", style=f"bold #0b1120 on {GOLD}").append("  ")
    if take.model:
        label.append(MODEL_NAMES[take.model], style=f"bold {model_color(take.model)}")
        if take.voice and width > 22:
            label.append("  ·  ", style=SLATE)
            label.append_text(cropped(take.voice, max(6, width - 30), ICE))
        if take.voice and width > 36:
            label.append(f"  ·  {take.rate:g}×", style=MUTED)
        label.append("  ·  ", style=SLATE)
    return label.append(take.format, style=MUTED)


class TakeCard(Static):
    def __init__(self, take: Take, *, badge="", generating=False):
        super().__init__()
        self.take = take
        self.badge = badge
        self.generating = generating
        self.started = monotonic()
        self.route = ""

    def on_mount(self):
        self.draw()

    def on_resize(self):
        self.draw()

    def playing(self, route: str):
        self.started = monotonic()
        self.generating = False
        self.route = route
        self.draw()

    @property
    def elapsed(self):
        return monotonic() - self.started

    def levels(self):
        """A short trail of real peaks from the currently playing file."""
        wave = self.take.waveform
        if not self.route or not wave:
            return ()
        now = int(self.elapsed * len(wave.peaks) / wave.seconds)
        return tuple(
            float(max(wave.peaks[max(0, end - 3) : max(0, end + 1)], default=0))
            for end in range(now - 39, now + 1, 3)
        )

    def draw(self):
        compact = self.app.compact
        width = self.content_size.width or max(
            1, self.app.dock_width - (3 if compact else 5)
        )
        colors = self.app.look.colors
        take = self.take
        wave = None if self.generating else take.waveform
        active = self.generating or bool(self.route)
        elapsed = self.elapsed
        clock = Text()
        if active:
            clock.append(
                timestamp(min(elapsed, wave.seconds) if wave else elapsed), style=GOLD
            )
        if wave:
            if active and width > 32:
                clock.append(" / ", style=SLATE)
            if not active or width > 32:
                clock.append(timestamp(wave.seconds), style=ICE)
        title = description(take, width - clock.cell_len - 2, self.badge)
        lines = [sides(title, clock, width), cropped(take.title, width, f"bold {ICE}")]
        if self.generating:
            # Reserve the same rows as the eventual waveform. A changing card
            # height otherwise resizes the camera twice as autoplay starts.
            if not compact:
                lines.append(Text())
            lines.append(meter(min(24, width), elapsed, colors))
            if not compact:
                lines.append(Text())
        elif wave:
            lines.append(
                waveform(
                    wave,
                    width,
                    1 if compact else 3,
                    elapsed if self.route else None,
                    colors=colors,
                )
            )
        if self.generating:
            status = Text("Rendering  ·  ", style=SKY).append(take.model, style=MUTED)
        elif self.route:
            status = Text(self.route, style=MINT)
        else:
            status = Text("✓  ", style=MINT).append(str(take.path), style=MUTED)
        status.truncate(width, overflow="ellipsis")
        lines.append(status)
        self.update(Text("\n").join(lines), layout=False)
