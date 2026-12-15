"""Keyboard reference and a no-credit test of the actual playback route."""

from time import monotonic

import numpy as np
from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Static

from .brand import (
    CORAL,
    GOLD,
    ICE,
    MINT,
    MUTED,
    SKY,
    SLATE,
    cropped,
    shortcuts,
    sides,
    small_logo,
)
from .playback import CHIME_RATE, Output, chime
from .player import waveform
from .takes import Waveform

DEVICES = {"auto": "Auto", "local": "This host", "mac": "Paired Mac"}
KEYS = (
    ("ctrl+o", "Choose model", "ctrl+g", "Edit script"),
    ("ctrl+t", "Browse takes", "ctrl+p", "Play or stop"),
    ("ctrl+r", "Recall script", "/", "Browse commands"),
    ("f2", "Whale camera", "f4", "Whale style"),
    ("f3", "Pause motion", "ctrl+q", "Quit"),
)


class Guide(ModalScreen):
    """Preview a route without changing it until the user presses Enter."""

    def __init__(self, mode: str):
        super().__init__()
        self.mode = mode
        self.detail = "Checking output…"
        self.color = MUTED
        self.testing = False
        self.wave = None
        self.started = 0.0

    def compose(self) -> ComposeResult:
        yield Static(id="guide")

    def on_mount(self):
        self.timer = self.set_interval(1 / 15, self.draw, pause=True)
        self.check()

    def on_resize(self):
        self.draw()

    def check(self, test=False):
        self.timer.pause()
        self.testing = test
        self.wave = None
        self.detail = "Starting sound check…" if test else "Checking output…"
        self.color = MUTED
        self.draw()
        self.inspect_output(Output(self.mode), test)

    def playing(self, route):
        # Use the exact samples sent to the player, including without FFmpeg.
        samples = np.frombuffer(chime(), dtype="<i2")
        peaks = np.abs(samples.reshape(-1, CHIME_RATE // 100)).max(axis=1)
        self.wave = Waveform(len(samples) / CHIME_RATE, np.sqrt(peaks / peaks.max()))
        self.started = monotonic()
        self.detail, self.color = route, MINT
        self.timer.resume()
        self.draw()

    @work(exclusive=True, group="sound-check")
    async def inspect_output(self, output, test):
        try:
            if test:
                await output.sound_check(self.playing)
                self.detail, self.color = "Sound check finished", MINT
            else:
                self.detail, self.color = await output.describe(), SKY
        except (ValueError, OSError) as exc:
            self.detail, self.color = str(exc), CORAL
        self.testing = False
        self.timer.pause()
        self.draw()

    def draw(self):
        w, h = self.app.size
        compact = w < 64 or h < 20
        self.set_class(compact, "compact")
        width = max(1, (w - 4) if compact else min(w - 4, 86) - 8)
        wide = width >= 55
        signed_in = bool(self.app.api.key)
        heading = Text("Quick guide", style=f"bold {ICE}")
        if wide:
            heading = (
                small_logo(self.app.look.colors)
                .append("   /   ", style=SLATE)
                .append_text(heading)
            )
        account = Text(
            "● Signed in" if signed_in else "L  Sign in",
            style=MINT if signed_in else GOLD,
        )
        rows = [sides(heading, account, width)]
        if not compact:
            rows.append(Text())
        devices = Text("Audio    ", style=f"bold {ICE}") if wide else Text()
        for device, label in DEVICES.items():
            if width < 36:
                label = device.capitalize()
            selected = device == self.mode
            devices.append(
                " " + label + " ",
                style=f"bold {MINT} on #244562" if selected else MUTED,
            )
        rows.append(
            sides(devices, Text("← → choose" if wide else "← →", style=SKY), width)
        )
        trace = Text()
        if self.wave:
            trace = waveform(
                self.wave,
                min(34, width // 2),
                1,
                monotonic() - self.started if self.testing else None,
                colors=self.app.look.colors,
            )
        rows.append(sides(cropped(self.detail, width, self.color), trace, width))
        if not compact:
            rows += [Text(), Text("─" * width, style=SLATE), Text()]
        room = max(0, h - len(rows) - (3 if compact else 7))
        for left, action, right, other in KEYS[:room]:
            line = Text(f" {left:<9}", style=f"bold {ICE}").append(action, style=MUTED)
            if wide:
                line.pad_right(max(0, width // 2 - line.cell_len))
                line.append(f" {right:<9}", style=f"bold {ICE}").append(
                    other, style=MUTED
                )
            rows.append(line)
        if not compact:
            rows.append(Text())
        hints = [
            ("t", "stop" if self.testing else "test sound"),
            ("enter", "use output"),
        ]
        if width < 42:
            hints = [("t", "stop" if self.testing else "test"), ("↵", "use")]
        rows.append(
            shortcuts(hints, Text("esc back" if wide else "esc", style=MUTED), width)
        )
        for row in rows:
            row.truncate(width, overflow="ellipsis")
        self.query_one("#guide", Static).update(Text("\n").join(rows))

    def on_key(self, event: events.Key):
        key = event.key
        if key in ("escape", "f1"):
            self.dismiss()
        elif key in ("left", "right"):
            choices = list(DEVICES)
            self.mode = choices[
                (choices.index(self.mode) + (1 if key == "right" else -1))
                % len(choices)
            ]
            self.check()
        elif key in ("t", "T"):
            self.check(not self.testing)
        elif key in ("l", "L") and not self.app.api.key:
            self.dismiss("login")
        elif key == "enter":
            self.dismiss(self.mode)
        else:
            return
        event.stop()
        event.prevent_default()
