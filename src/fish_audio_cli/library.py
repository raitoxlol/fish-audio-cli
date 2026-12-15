"""The take browser works offline. Only the selected file is decoded."""

from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static, TextArea

from .brand import (
    GOLD,
    ICE,
    MINT,
    MODEL_NAMES,
    MUTED,
    SKY,
    cropped,
    model_color,
    shortcuts,
    sides,
)
from .player import description, timestamp, waveform
from .takes import Take


def panel_width(width: int, compact: bool) -> int:
    """Width inside the modal before the first layout event arrives."""
    outer = min(100, width if compact else width * 96 // 100)
    return max(1, outer - (4 if compact else 6))


class Library(ModalScreen):
    def __init__(self, takes: list[Take]):
        super().__init__()
        self.takes = takes
        self.index = 0
        self.pin = None

    def compose(self) -> ComposeResult:
        with Vertical(id="browser"):
            yield Static(id="library-title")
            yield Static(id="recordings")
            yield Static(id="preview")
            yield Static(id="library-keys")

    def on_mount(self):
        self.select(0)

    def on_resize(self):
        self.draw()

    @property
    def rows(self):
        return min(
            len(self.takes), max(1, self.app.size.height - (7 if self.small else 16))
        )

    @property
    def small(self):
        return self.app.size.height < 20 or self.app.size.width < 60

    def select(self, index):
        self.index = index % len(self.takes)
        self.draw()
        self.analyze(self.takes[self.index])

    @work(exclusive=True, group="preview")
    async def analyze(self, take: Take):
        await take.analyze()
        if self.is_mounted and self.takes[self.index] is take:
            self.draw()

    def draw(self):
        self.set_class(self.small, "compact")
        width = panel_width(self.app.size.width, self.small)
        self.query_one("#library-title").update(
            sides(
                Text("Takes", style=f"bold {ICE}"),
                Text(f"{self.index + 1} / {len(self.takes)}", style=SKY),
                width,
            )
        )
        rows = self.rows
        start = min(max(0, self.index - rows // 2), len(self.takes) - rows)
        lines = []
        for i in range(start, start + rows):
            item = self.takes[i]
            selected = i == self.index
            marker = (
                "A"
                if self.pin == i
                else "B"
                if self.pin is not None and selected
                else "›"
                if selected
                else " "
            )
            line = Text(
                f" {marker} ", style=f"bold {GOLD if self.pin is not None else MINT}"
            )
            line.append(f"{i + 1:02}  ", style=ICE if selected else MUTED)
            if width >= 45:
                line.append(
                    f"{MODEL_NAMES.get(item.model, 'Saved'):12}",
                    style=model_color(item.model) if item.model else MUTED,
                )
            line.append_text(cropped(item.title, width, ICE if selected else MUTED))
            suffix = (
                Text(item.format + " ", style=MUTED)
                if width >= 45 or item.text
                else Text()
            )
            line = sides(line, suffix, width)
            if selected:
                line.stylize("on #1e3850")
            lines.append(line)
        self.query_one("#recordings").update(Text("\n").join(lines))
        take = self.takes[self.index]
        wave = take.waveform
        details = [
            sides(
                description(take, width - 8),
                Text(timestamp(wave.seconds) if wave else "", style=ICE),
                width,
            )
        ]
        if wave:
            details.append(
                waveform(
                    wave, width, 1 if self.small else 3, colors=self.app.look.colors
                )
            )
        details.append(cropped(str(take.path), width, MUTED))
        self.query_one("#preview").update(Text("\n").join(details))
        comparing = self.pin is not None and self.pin != self.index
        enter = "↵" if width < 42 else "enter"
        actions = [(enter, "compare" if comparing else "play")]
        if len(self.takes) > 1:
            actions.append(("space", "unpin" if self.pin is not None else "pin A"))
        if take.text:
            actions.append(("e", "edit"))
        actions.append(("↑↓", "browse"))
        self.query_one("#library-keys").update(
            shortcuts(
                actions, Text("esc" if width < 42 else "esc back", style=MUTED), width
            )
        )

    def on_key(self, event: events.Key):
        key = event.key
        if key in ("up", "down"):
            self.select(self.index + (1 if key == "down" else -1))
        elif key in ("home", "end"):
            self.select(0 if key == "home" else -1)
        elif key in ("pageup", "pagedown"):
            self.select(
                max(
                    0,
                    min(
                        len(self.takes) - 1,
                        self.index + (self.rows if key == "pagedown" else -self.rows),
                    ),
                )
            )
        elif key == "space" and len(self.takes) > 1:
            if self.pin is None:
                self.pin = self.index
                self.select(self.index + 1)
            else:
                self.pin = None
                self.draw()
        elif key == "e" and self.takes[self.index].text:
            self.dismiss(("edit", [self.takes[self.index]]))
        elif key == "enter":
            queue = [self.takes[self.index]]
            if self.pin is not None and self.pin != self.index:
                queue.insert(0, self.takes[self.pin])
            # Dismissal and the playback worker run on separate event queues.
            # Avoid flashing the welcome screen between the library and player.
            self.app.delay_update()
            self.dismiss(("play", queue))
        elif key in ("escape", "ctrl+t"):
            self.dismiss()
        else:
            return
        event.stop()
        event.prevent_default()


class Editor(ModalScreen):
    """Keep long scripts and pasted paragraphs out of the one-line prompt."""

    def __init__(self, script: str, model: str):
        super().__init__()
        self.model = model
        self.editor = TextArea(
            script, soft_wrap=True, tab_behavior="focus", show_line_numbers=True
        )

    def compose(self) -> ComposeResult:
        with Vertical(id="editor"):
            yield Static(id="editor-title")
            yield self.editor
            yield Static(id="editor-keys")

    def on_mount(self):
        self.editor.focus()
        self.editor.move_cursor(self.editor.document.end)
        self.draw()

    def on_resize(self):
        self.draw()

    def on_text_area_changed(self):
        self.draw()

    def draw(self):
        compact = self.app.size.height < 16 or self.app.size.width < 46
        self.set_class(compact, "compact")
        width = panel_width(self.app.size.width, compact)
        name = Text("Script  ", style=f"bold {ICE}").append(
            MODEL_NAMES[self.model], style=model_color(self.model)
        )
        self.query_one("#editor-title").update(
            sides(name, Text(f"{len(self.editor.text)} chars", style=MUTED), width)
        )
        self.query_one("#editor-keys").update(
            shortcuts(
                [("ctrl+s", "generate"), ("enter", "new line"), ("ctrl+z", "undo")],
                Text("esc back", style=MUTED),
                width,
            )
        )

    def on_key(self, event: events.Key):
        if event.key == "ctrl+s" and self.editor.text.strip():
            if self.app.job:
                self.notify("Wait for the current take to finish before generating.")
            elif self.editor.text.split(maxsplit=1)[0] == "/login":
                self.notify(
                    "Use /login in the studio prompt to sign in.", severity="warning"
                )
            else:
                self.dismiss(self.editor.text.strip())
        elif event.key == "escape":
            self.dismiss()
        else:
            return
        event.stop()
        event.prevent_default()
