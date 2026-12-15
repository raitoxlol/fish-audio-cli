"""A live, non-destructive preview of the terminal whale."""

from dataclasses import replace

from rich.text import Text
from textual import events, on
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Static
from textual.widgets.input import Selection

from .brand import (
    CORAL,
    ICE,
    MINT,
    MUTED,
    SLATE,
    cropped,
    shortcuts,
    sides,
    small_logo,
    spectrum,
)
from .preferences import DEFAULT_LOOK, FINISHES, PALETTES, WhaleStyle, parse_colors
from .scene import WhaleView


def custom_look(look: WhaleStyle, value: str) -> WhaleStyle:
    """Accept the same gradient names and color strings in /theme and the editor."""
    if value.lower() in ("default", "reset"):
        return DEFAULT_LOOK
    if value.lower() == "custom":
        if not look.custom:
            raise ValueError("Press F4 then C to create your own gradient.")
        return replace(look, colors=look.custom)
    preset = PALETTES.get(value.title())
    return replace(look, colors=preset or parse_colors(value))


class Appearance(ModalScreen):
    AUTO_FOCUS = ""

    def __init__(self, home: WhaleView):
        super().__init__()
        self.home = home
        self.look = home.look
        self.palettes = list(PALETTES.values())
        if self.look.custom:
            self.palettes.append(self.look.custom)
        self.view = WhaleView(monitor=True, look=self.look, id="style-whale")
        self.hexes = Input(id="hexes", placeholder="#ffcc88 #ff3399 #7744ff")
        self.hexes.display = False
        self.before_edit = None

    def compose(self) -> ComposeResult:
        with Vertical(id="style-stage"):
            yield Static(id="style-header")
            yield self.view
            with Vertical(id="style-panel"):
                yield Static(id="palette-strip")
                yield Static(id="color-values")
                yield self.hexes
                yield Static(id="switches")
            yield Static(id="style-keys")

    def on_mount(self):
        self.view.elapsed = self.home.elapsed
        self.view.paused = self.home.paused
        self.on_resize()

    def on_resize(self):
        width, height = self.app.size
        self.set_class(height < 21 or width < 58, "compact")
        self.set_class(21 <= height < 28, "short")
        self.draw()

    def draw(self, error=""):
        look = self.look
        self.view.look = look
        self.view.draw()
        strip = self.query_one("#palette-strip", Static)
        stage = min(self.app.size.width, 110)
        compact = self.has_class("compact")
        width = max(1, stage - (2 if compact else 10))
        narrow = width < 46
        self.query_one("#style-header").update(
            Text("Whale style", style=f"bold {ICE}")
            if narrow
            else small_logo(look.colors)
            .append("  /  ", style=SLATE)
            .append("Whale style", style=MUTED)
        )
        title = Text(f"‹ {look.name} ›  ", style=f"bold {ICE}")
        ramp = Text()
        length = max(1, width - title.cell_len)
        for x in range(length):
            ramp.append(
                "━" if narrow else "█",
                style=spectrum(round(32 * x / max(1, length - 1)), colors=look.colors),
            )
        strip.update(title.append_text(ramp))
        values = Text()
        for color in look.colors:
            values.append("■ ", style=color).append(color.upper(), style=ICE).append(
                "  "
            )
        self.query_one("#color-values").update(
            sides(values, Text("c custom", style=MUTED), width)
        )
        if self.before_edit:
            switches = cropped(
                error or "Enter 2 to 5 hex colors separated by spaces",
                width,
                CORAL if error else MUTED,
            )
            if narrow and not error:
                switches = Text("2–5 hex colors", style=MUTED)
            hints = [("enter", "save"), ("esc", "back")]
            right = Text()
        else:
            switches = Text("↑↓ ", style=MUTED).append(look.finish, style=f"bold {ICE}")
            for key, label, enabled in (
                ("w", "Waves", look.waves),
                ("s", "Stars", look.stars),
            ):
                switches.append(f"  {key} ", style=MUTED)
                switches.append(
                    label if narrow else f"{label} {'on' if enabled else 'off'}",
                    style=MINT if enabled else SLATE,
                )
            if width >= 64:
                switches = sides(switches, Text("r reverse", style=MUTED), width)
            switches.truncate(width)
            hints = [
                ("←→", "color"),
                ("c", "hex" if narrow else "custom"),
                ("space", "resume" if self.view.paused else "pause"),
                ("0", "reset"),
            ]
            right = Text(
                "↵ save  esc" if narrow else "enter save   esc cancel", style=ICE
            )
        self.query_one("#switches").update(switches)
        footer = self.query_one("#style-keys", Static)
        footer.update(shortcuts(hints, right, stage - (2 if compact else 6)))

    def edit_colors(self):
        self.before_edit = self.look
        self.query_one("#color-values").display = False
        self.hexes.display = True
        self.hexes.value = " ".join(self.look.colors)
        self.hexes.focus()
        self.hexes.selection = Selection(0, len(self.hexes.value))
        self.draw()

    @on(Input.Changed, "#hexes")
    def preview(self, event):
        event.stop()
        if self.before_edit:
            try:
                self.look = custom_look(self.look, self.hexes.value.strip())
            except ValueError:
                return
            self.draw()

    @on(Input.Submitted, "#hexes")
    def apply_hex(self, event):
        event.stop()
        try:
            self.look = custom_look(self.look, event.value.strip())
        except ValueError as exc:
            self.draw(str(exc))
            return
        self.save()

    def save(self):
        try:
            self.look.save()
        except OSError as exc:
            self.notify(
                f"Couldn't save whale settings. {exc}", severity="error", markup=False
            )
            return
        self.dismiss(self.look)

    def on_key(self, event: events.Key):
        key = event.key
        if self.before_edit:
            if key != "escape":
                return
            self.look = self.before_edit
            self.before_edit = None
            self.set_focus(None)
            self.hexes.display = False
            self.query_one("#color-values").display = True
        elif key in ("escape", "f4"):
            self.dismiss()
        elif key == "enter":
            self.save()
        elif key == "c":
            self.edit_colors()
        elif key in ("left", "right"):
            index = self.palettes.index(self.look.colors)
            index = (index + (1 if key == "right" else -1)) % len(self.palettes)
            self.look = replace(self.look, colors=self.palettes[index])
        elif key in ("up", "down"):
            index = (
                FINISHES.index(self.look.finish) + (1 if key == "down" else -1)
            ) % len(FINISHES)
            self.look = replace(self.look, finish=FINISHES[index])
        elif key == "w":
            self.look = replace(self.look, waves=not self.look.waves)
        elif key == "s":
            self.look = replace(self.look, stars=not self.look.stars)
        elif key == "r":
            self.look = replace(self.look, colors=self.look.colors[::-1])
            if self.look.colors not in self.palettes:
                self.palettes.append(self.look.colors)
        elif key == "space":
            self.view.paused = not self.view.paused
        elif key == "0":
            self.look = DEFAULT_LOOK
            self.palettes = list(PALETTES.values())
        else:
            return
        event.stop()
        event.prevent_default()
        self.draw()
