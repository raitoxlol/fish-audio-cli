import asyncio
from pathlib import Path
from typing import ClassVar

import httpx
from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Input, LoadingIndicator, Static
from textual.worker import Worker

from .api import FORMATS, MODELS, destination, play, speed

COMMANDS = {
    "/voices": "Search by title or --mine",
    "/voice": "Pick a result by number, ID or default",
    "/model": "Choose a speech model",
    "/speed": "Speaking rate · 0.5 to 2",
    "/format": "mp3, wav or opus",
    "/play": "Play latest take or /play 2",
    "/takes": "List saved audio in ./takes",
    "/transcribe": "Send a local audio file to Fish Audio",
    "/login": "Enter a session API key",
    "/clear": "Clear the screen",
    "/quit": "Exit studio",
}


class Prompt(Input):
    async def _on_key(self, event: events.Key):
        if event.key in ("up", "down", "tab"):
            event.stop()
            event.prevent_default()
            self.app.navigate(event.key)
        else:
            await super()._on_key(event)


class Studio(App):
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { background: #101419; color: #e4e8eb; padding: 0 2; }
    #brand { height: 3; content-align: left middle; border-bottom: solid #2a343e; }
    #feed { height: 1fr; scrollbar-size: 1 1; }
    #feed Static { padding: 0 1; margin-top: 1; }
    #welcome { text-align: center; padding-top: 1; }
    #palette { background: #192129; height: auto; max-height: 40%; padding: 0 1; }
    #settings { color: #94dacf; height: 1; }
    #box { height: 3; background: #1a242c; border-left: thick #68e3cc; }
    #box Static { width: 4; content-align: center middle; height: 3; color: #68e3cc; }
    Prompt, Prompt:focus { border: none; background: transparent; padding: 1 0; width: 1fr; height: 3; }
    Prompt>.input--placeholder { color: #889aa9; }
    #keys { color: #8fa2b2; height: 2; padding-top: 0; }
    LoadingIndicator { height: 1; color: #68e3cc; background: transparent; }
    """
    BINDINGS: ClassVar = [
        ("escape", "cancel", "Cancel"),
        ("ctrl+p", "replay", "Play"),
        ("ctrl+q", "quit", "Quit"),
        ("pageup", "older", "Older"),
        ("pagedown", "newer", "Newer"),
    ]

    def __init__(self, api):
        super().__init__()
        self.api = api
        self.model = MODELS[0]
        self.voice = None
        self.label = "Default"
        self.rate = 1
        self.fmt = "mp3"
        self.results = []
        self.history = []
        self.index = 0
        self.draft = ""
        self.options = []
        self.selected = 0
        self.job = None
        self.prompt = Prompt(
            placeholder="Write a line to speak, or type / for commands…",
            select_on_focus=False,
        )

    def compose(self) -> ComposeResult:
        yield Static(
            "[bold #68e3cc]  ≋ [/][bold] Fish Audio[/]   [#899cab]／  Studio[/]",
            id="brand",
        )
        with VerticalScroll(id="feed", can_focus=False):
            yield Static(
                "[#68e3cc]▁▂▃▂▅▇▄▂▅▃▁  [bold]><(((°>[/]  ▁▃▅▂▄▇▅▂▃▂▁[/]\n\n[bold]What should we say?[/]\n\n[#a9bbc9]/voices   Find a voice     /speed   Set the pace[/]\n[#a9bbc9]/takes    Saved audio      /play    Listen back[/]"
                + (
                    "\n\n[#efbf80]/login   Add a Fish Audio API key to start[/]"
                    if not self.api.key
                    else ""
                ),
                id="welcome",
            )
        yield LoadingIndicator()
        yield Static(id="palette")
        yield Static(id="settings", markup=False)
        with Horizontal(id="box"):
            yield Static("❯")
            yield self.prompt
        yield Static(id="keys")

    def on_mount(self):
        self.query_one(LoadingIndicator).display = False
        self.prompt.focus()
        self.status()
        self.menu()

    def status(self):
        self.query_one("#settings", Static).update(
            f" {self.label[:22]}  ·  {self.model}  ·  {self.rate:g}×  ·  {self.fmt.upper()}"
        )
        hint = (
            "esc cancel"
            if self.job or self.prompt.password
            else "↵ submit   ↑ history   ^P play   ^Q quit"
        )
        if self.options and not self.job and not self.prompt.password:
            hint = "↑↓ select   tab complete   ↵ run   esc dismiss"
        self.query_one("#keys", Static).update(
            " " + hint + ("   ·   /login" if not self.api.key else "")
        )

    def log_line(self, message, color="#a8bbca"):
        feed = self.query_one("#feed")
        for widget in feed.query("#welcome"):
            widget.display = False
        feed.mount(Static(Text(message, style=color)))
        feed.scroll_end(animate=False)

    @on(Input.Changed)
    def menu(self):
        value = self.prompt.value
        self.selected = 0
        self.options = []
        if self.index < len(self.history) and value != self.history[self.index]:
            self.index = len(self.history)
        if (
            value.startswith("/")
            and not self.prompt.password
            and self.index == len(self.history)
        ):
            self.options = [
                (cmd, desc) for cmd, desc in COMMANDS.items() if cmd.startswith(value)
            ]
            for cmd, choices in [
                ("/model", MODELS),
                ("/format", FORMATS),
                (
                    "/voice",
                    [str(i + 1) for i in range(len(self.results))] + ["default"],
                ),
            ]:
                if value.startswith(cmd + " "):
                    self.options = [
                        (
                            cmd + " " + choice,
                            self.results[int(choice) - 1][1]
                            if choice.isdigit()
                            else "",
                        )
                        for choice in choices
                        if (cmd + " " + choice).startswith(value)
                    ]
        self.draw_menu()

    def draw_menu(self):
        palette = self.query_one("#palette", Static)
        palette.display = bool(self.options)
        lines = Text()
        start = max(0, self.selected - 2)
        for i, (cmd, desc) in enumerate(
            self.options[start : start + min(5, max(1, self.size.height // 3))], start
        ):
            if i > start:
                lines.append("\n")
            lines.append(
                ("› " if self.selected == i else "  ")
                + f"{cmd:16} {desc}"[: max(1, self.size.width - 9)],
                style="bold #68e3cc" if i == self.selected else "#a3b4c4",
            )
        palette.update(lines)
        self.status()

    def navigate(self, key):
        if self.prompt.password:
            return
        if self.options:
            if key == "tab":
                command = self.options[self.selected][0]
                self.fill(command if command == "/login" else command + " ")
            else:
                self.selected = (self.selected + (1 if key == "down" else -1)) % len(
                    self.options
                )
                self.draw_menu()
        elif key != "tab":
            if self.index == len(self.history):
                self.draft = self.prompt.value
            self.index = max(
                0, min(len(self.history), self.index + (1 if key == "down" else -1))
            )
            self.fill((self.history + [self.draft])[self.index])

    def fill(self, value):
        self.prompt.value = value
        self.prompt.cursor_position = len(value)

    def action_older(self):
        self.query_one("#feed").scroll_page_up()

    def action_newer(self):
        self.query_one("#feed").scroll_page_down()

    def action_cancel(self):
        if self.job:
            self.job.cancel()
        else:
            self.fill("")
            self.prompt.password = False
            self.prompt.placeholder = "Write a line to speak, or type / for commands…"
            self.index = len(self.history)
            self.status()

    def action_replay(self):
        if not self.job and not self.prompt.password:
            self.start("/play")

    @on(Input.Submitted)
    def submit(self):
        if self.job:
            return
        line = self.prompt.value.strip()
        if not line:
            return
        if self.prompt.password:
            if not line.isascii() or any(c.isspace() for c in line):
                self.log_line("Invalid key format.", "#efbf80")
                return
            self.api.key = line
            self.action_cancel()
            self.log_line("Key set for this session.", "#68e3cc")
            return
        if self.options and (
            self.selected
            or self.prompt.value.endswith(" ")
            or (line not in COMMANDS and " " not in line)
        ):
            line = self.options[self.selected][0]
        self.fill("")
        self.index = len(self.history)
        if line == "/login":
            self.prompt.password = True
            self.prompt.placeholder = (
                "Paste key from fish.audio/app/api-keys · session only"
            )
            self.status()
            return
        if line.startswith("/login "):
            self.log_line("Type /login alone, then enter the key in the masked prompt.")
            return
        self.history.append(line)
        self.index = len(self.history)
        self.start(line)

    def start(self, line):
        self.job = self.run_worker(self.execute(line))
        self.query_one(LoadingIndicator).display = True
        self.status()

    async def execute(self, line):
        try:
            await self.dispatch(line)
        except asyncio.CancelledError:
            self.log_line("Cancelled.")
        except (ValueError, OSError, httpx.HTTPError, KeyError, IndexError) as exc:
            self.log_line(f"×  {exc}", "#ffac92")

    def on_worker_state_changed(self, event: Worker.StateChanged):
        if event.worker is self.job and self.job.is_finished:
            self.job = None
            self.query_one(LoadingIndicator).display = False
            self.status()
            self.menu()

    async def dispatch(self, line):
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        if cmd == "/quit":
            self.exit()
            return
        if cmd == "/clear":
            await self.query_one("#feed").remove_children()
            return
        self.log_line("❯  " + line, "bold #e4e8eb")
        if cmd == "/voices":
            self.results = await self.api.voices(arg)
            self.log_line(
                "\n".join(
                    f" {i}   {title}  ·  {vid}"
                    for i, (vid, title) in enumerate(self.results, 1)
                )
                or "No matches."
            )
            if self.results and not self.prompt.value:
                self.fill("/voice ")
            return
        if cmd == "/voice" and arg:
            if arg == "default":
                self.voice, self.label = None, "Default"
            elif arg.isdigit() and len(arg) < 4:
                if not 1 <= int(arg) <= len(self.results):
                    raise ValueError("Choose a number from /voices.")
                self.voice, self.label = self.results[int(arg) - 1]
            else:
                self.voice = self.label = arg
        elif cmd == "/model" and arg in MODELS:
            self.model = arg
        elif cmd == "/format" and arg in FORMATS:
            self.fmt = arg
        elif cmd == "/speed" and arg:
            self.rate = speed(arg)
        elif cmd in ("/takes", "/play"):
            files = sorted(
                (
                    p
                    for p in Path("takes").glob("take-*")
                    if p.suffix[1:] in FORMATS and p.is_file()
                ),
                reverse=True,
            )
            if not files:
                raise ValueError("No takes in ./takes yet.")
            if cmd == "/takes":
                self.log_line(
                    "\n".join(f" {i}   {p.name}" for i, p in enumerate(files[:20], 1))
                )
                return
            n = int(arg or "1")
            if not 1 <= n <= len(files):
                raise ValueError("Choose a number from /takes.")
            self.log_line("▶  " + files[n - 1].name)
            await play(files[n - 1])
            return
        elif cmd == "/transcribe" and arg:
            self.log_line(await self.api.transcribe(Path(arg).expanduser()), "#68e3cc")
            return
        elif line.startswith("/"):
            if cmd in ("/model", "/format", "/voice") and not arg:
                self.fill(cmd + " ")
            self.log_line(COMMANDS.get(cmd, "Unknown command. Type / to browse."))
            return
        else:
            path = await self.api.speak(
                line, self.voice, self.model, self.rate, destination(self.fmt)
            )
            self.log_line(
                f"✓  {path}  ·  {path.stat().st_size / 1024:.1f} KB  ·  ^P play",
                "#68e3cc",
            )
            return
        self.log_line(
            f"✓  {self.label}  ·  {self.model}  ·  {self.rate:g}×  ·  {self.fmt}",
            "#68e3cc",
        )
