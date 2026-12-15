"""Browse and listen to recordings offline without leaving the script."""

import asyncio
from time import monotonic

from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static, TextArea
from textual.worker import get_current_worker

from .brand import (
    CORAL,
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
        self.listening = None
        self.listener = None
        self.audio_lock = asyncio.Lock()
        self.started = None
        self.error = ""

    def compose(self) -> ComposeResult:
        with Vertical(id="browser"):
            yield Static(id="library-title")
            yield Static(id="recordings")
            yield Static(id="preview")
            yield Static(id="library-keys")

    def on_mount(self):
        self.timer = self.set_interval(1 / 15, self.draw_preview, pause=True)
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
        self.stop_listening()
        self.index = index % len(self.takes)
        self.draw()
        self.analyze(self.takes[self.index])

    @work(exclusive=True, group="preview")
    async def analyze(self, take: Take):
        await take.analyze()
        if self.is_mounted and self.takes[self.index] is take:
            self.draw_preview()

    def stop_listening(self):
        if self.listener:
            self.listener.cancel()
        self.listener = self.listening = self.started = None
        self.timer.pause()
        self.error = ""

    def listen(self, index):
        self.stop_listening()
        self.listening = index
        self.listener = self.run_worker(self.play_clip(self.takes[index]))
        self.draw()

    async def play_clip(self, take):
        worker = get_current_worker()

        def playing(_route):
            if self.listener is worker:
                self.app.current_take = take
                self.started = monotonic()
                self.timer.resume()
                self.draw_preview()

        try:
            # A fast A/B switch must let the previous player exit first.
            async with self.audio_lock:
                await self.app.output.send(take.path, playing)
        except (ValueError, OSError) as exc:
            if self.listener is worker:
                self.error = str(exc)
        finally:
            if self.listener is worker and self.is_mounted:
                self.timer.pause()
                self.listener = self.listening = self.started = None
                self.draw()

    @property
    def comparing(self):
        return self.pin is not None and self.pin != self.index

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
            line.append(f"{i + 1:02}", style=ICE if selected else MUTED)
            line.append("▶ " if self.listening == i else "  ", style=MINT)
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
        self.draw_preview()
        actions = []
        if self.comparing:
            actions.append(("a/b", "listen"))
        if not self.comparing or self.listener:
            actions.append(("p", "stop" if self.listener else "listen"))
        if len(self.takes) > 1:
            actions.append(("space", "unpin" if self.pin is not None else "pin A"))
        enter = "↵" if width < 42 else "enter"
        actions.append((enter, "compare" if self.comparing else "play"))
        if self.takes[self.index].text:
            actions.append(("e", "edit"))
        actions.append(("↑↓", "browse"))
        self.query_one("#library-keys").update(
            shortcuts(
                actions, Text("esc" if width < 42 else "esc back", style=MUTED), width
            )
        )

    def draw_preview(self):
        width = panel_width(self.app.size.width, self.small)
        i = self.index if self.listening is None else self.listening
        take = self.takes[i]
        wave = take.waveform
        elapsed = None
        clock = Text()
        if self.started is not None:
            elapsed = monotonic() - self.started
            if wave:
                elapsed = min(elapsed, wave.seconds)
            clock.append("▶ " + timestamp(elapsed), style=MINT)
            if wave:
                clock.append(" / ", style=MUTED)
        elif self.listener:
            clock.append("Starting…", style=SKY)
        if wave and (not self.listener or self.started is not None):
            clock.append(timestamp(wave.seconds), style=ICE)
        badge = "A" if i == self.pin else "B" if self.comparing else ""
        label = description(take, width - clock.cell_len - 1, badge)
        details = [sides(label, clock, width)]
        rows = 1 if self.small else 3
        if wave:
            details.append(
                waveform(wave, width, rows, elapsed, colors=self.app.look.colors)
            )
        else:
            details.extend(Text() for _ in range(rows))
        details.append(
            cropped(self.error or str(take.path), width, CORAL if self.error else MUTED)
        )
        self.query_one("#preview").update(Text("\n").join(details))

    async def leave(self, *, play=None, edit=None):
        self.stop_listening()
        # Textual cancels all screen workers on dismissal. Let the player's
        # shutdown finish before it can be cancelled twice or a queue starts.
        async with self.audio_lock:
            with self.app.batch_update():
                if play:
                    mounted = self.app.start("/play", queue=play)
                    if mounted is not None:
                        await mounted
                self.dismiss(edit)

    async def on_key(self, event: events.Key):
        key = event.key.lower()
        if key in ("p", "ctrl+p"):
            if self.listener:
                self.stop_listening()
                self.draw()
            else:
                self.listen(self.index)
        elif key in ("a", "b") and self.comparing:
            self.listen(self.pin if key == "a" else self.index)
        elif key in ("up", "down"):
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
            self.stop_listening()
            if self.pin is None:
                self.pin = self.index
                self.select(self.index + 1)
            else:
                self.pin = None
                self.draw()
        elif key == "e" and self.takes[self.index].text:
            await self.leave(edit=self.takes[self.index].text)
        elif key == "enter":
            queue = [self.takes[self.index]]
            if self.comparing:
                queue.insert(0, self.takes[self.pin])
            await self.leave(play=queue)
        elif key in ("escape", "ctrl+t"):
            await self.leave()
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
