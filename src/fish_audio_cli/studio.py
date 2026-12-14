import asyncio
from pathlib import Path
from typing import ClassVar

import httpx
from rich.style import Style
from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Input, Static
from textual.worker import Worker

from .api import FORMATS, MODELS, destination, speed
from .auth import login, logout
from .brand import GOLD, ICE, MINT, MUTED, shortcuts, small_logo, voice_settings
from .playback import Output
from .scene import Cinema, WhaleView

PLACEHOLDER = "What should we say?"
COMMANDS = {
    "/voices": "Search by title or --mine",
    "/voice": "Pick a result by number, ID or default",
    "/model": "Choose a speech model",
    "/speed": "Speaking rate · 0.5 to 2",
    "/format": "mp3, wav or opus",
    "/play": "Play latest take or /play 2",
    "/autoplay": "Play new takes automatically · on or off",
    "/output": "auto, local or browser",
    "/takes": "List saved audio in ./takes",
    "/transcribe": "Send a local audio file to Fish Audio",
    "/whale": "Open the full-screen whale camera",
    "/login": "Sign in with an API key",
    "/logout": "Remove the saved API key",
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
    CSS_PATH = "studio.tcss"
    BINDINGS: ClassVar = [
        ("escape", "cancel", "Cancel"),
        ("f2", "whale", "Whale camera"),
        ("f3", "motion", "Pause or resume whale"),
        ("ctrl+p", "replay", "Play"),
        ("ctrl+q", "quit", "Quit"),
        ("pageup", "older", "Older"),
        ("pagedown", "newer", "Newer"),
    ]

    def __init__(self, api):
        super().__init__()
        self.api = api
        self.autoplay = True
        self.output = Output()
        self.model = MODELS[0]
        self.voice = None
        self.label = "Default voice"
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
            placeholder=PLACEHOLDER,
            select_on_focus=False,
        )

    def compose(self) -> ComposeResult:
        with Vertical(id="stage"):
            yield WhaleView(id="logo")
            yield Static(id="mast")
            yield VerticalScroll(id="feed", can_focus=False)
            with Vertical(id="dock"):
                yield Static(id="palette")
                yield Static(id="activity")
                with Vertical(id="composer"):
                    with Horizontal(id="entry"):
                        yield Static("❯", id="chevron")
                        yield self.prompt
                    yield Static(id="settings")
                yield Static(id="keys")

    def on_mount(self):
        self.query_one("#activity").display = False
        self.prompt.focus()
        self.resize_studio()
        self.menu()

    async def on_unmount(self):
        await self.output.close()

    async def play_take(self, path):
        self.query_one("#activity", Static).update("▂▅▇▃▆▂   Preparing playback…")

        def notify(message):
            if message.startswith("http://"):
                self.log_line(message, Style(color=MINT, underline=True, link=message))
            else:
                self.log_line(message, MINT)

        await self.output.send(path, notify)

    def action_motion(self):
        view = self.screen.query_one(WhaleView)
        view.paused = not view.paused
        view.draw()

    def action_whale(self):
        if (
            not isinstance(self.screen, Cinema)
            and not self.prompt.password
            and not self.job
        ):
            self.push_screen(
                Cinema(self.query_one("#logo", WhaleView)), self.camera_closed
            )

    def camera_closed(self, _result):
        self.resize_studio()
        self.prompt.focus()

    def on_resize(self):
        if (
            self.is_mounted
            and not isinstance(self.screen, Cinema)
            and self.query("#stage")
        ):
            self.call_after_refresh(self.resize_studio)

    def resize_studio(self):
        self.screen.set_class(self.size.height < 18 or self.size.width < 54, "compact")
        height = self.size.height - (4 if self.compact else 8)
        self.query_one("#logo").styles.height = max(1, min(height, 29))
        self.query_one("#mast", Static).update(
            Text("≋  Fish Audio", style=f"bold {MINT}")
            if self.compact
            else small_logo()
        )
        self.draw_menu()

    @property
    def compact(self):
        return self.screen.has_class("compact")

    @property
    def dock_width(self):
        return min(98, self.size.width) - (2 if self.compact else 4)

    def status(self):
        width = self.dock_width
        secret = self.prompt.password
        self.query_one("#composer").set_class(secret, "secret")
        self.query_one("#chevron", Static).update("◆" if secret else "❯")
        if secret:
            settings = Text("fish.audio/app/api-keys", style=GOLD)
            if width >= 62:
                settings.append("   ·   Saves to system keyring", style=MUTED)
        else:
            available = width - (3 if self.compact else 8)
            settings = voice_settings(
                self.label, self.model, self.rate, self.fmt, available
            )
        self.query_one("#settings", Static).update(settings)
        if self.job or secret:
            hints = [("esc", "cancel")]
        elif self.options:
            hints = [
                ("↑↓", "select"),
                ("tab", "complete"),
                ("enter", "run"),
                ("esc", "close"),
            ]
        else:
            hints = [
                ("/", "commands"),
                ("f2", "whale"),
                ("↑", "history"),
                ("ctrl+p", "play"),
                ("ctrl+q", "quit"),
            ]
        auth = Text()
        if not secret and not self.options and not self.job:
            if self.api.key:
                auth.append("● ", style=MINT).append("Signed in", style=MUTED)
            else:
                auth.append("/login", style=GOLD)
                if width > 52:
                    auth.append(" sign in", style=MUTED)
        if self.options and not self.job:
            auth.append(f"{self.selected + 1}/{len(self.options)}", style=MUTED)
        self.query_one("#keys", Static).update(
            shortcuts(hints, auth, width - (0 if self.compact else 2))
        )

    def log_line(self, message, color=MUTED, *, request=False):
        self.screen.add_class("session")
        feed = self.query_one("#feed", VerticalScroll)
        feed.mount(
            Static(Text(message, style=color), classes="request" if request else "")
        )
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
                ("/autoplay", ("on", "off")),
                ("/output", ("auto", "local", "browser")),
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
        # Keep the prompt visible when the list grows in a short terminal.
        rows = min(
            6, max(1, self.size.height - (7 if self.compact else 15)), len(self.options)
        )
        needed = rows + (4 if self.compact else 10) + 29
        self.query_one("#logo").display = not self.screen.has_class("session") and (
            not self.options or self.size.height >= needed
        )
        start = min(max(0, self.selected - rows // 2), len(self.options) - rows)
        width = self.dock_width - (1 if self.compact else 3)
        lines = []
        for i in range(start, start + rows):
            cmd, desc = self.options[i]
            selected = i == self.selected
            line = Text(" › " if selected else "   ", style=MINT)
            line.append(f"{cmd:20}", style=f"bold {MINT}" if selected else ICE)
            line.append(desc, style=ICE if selected else MUTED)
            line.truncate(max(1, width), overflow="ellipsis", pad=True)
            if selected:
                line.stylize("on #213953")
            lines.append(line)
        palette.update(Text("\n").join(lines))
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
            self.prompt.placeholder = PLACEHOLDER
            self.index = len(self.history)
            self.status()

    def action_replay(self):
        if (
            not self.job
            and not self.prompt.password
            and not isinstance(self.screen, Cinema)
        ):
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
            self.action_cancel()
            self.start("/login", key=line)
            return
        if self.options and (
            self.selected
            or self.prompt.value.endswith(" ")
            or (line not in COMMANDS and " " not in line)
        ):
            choice = self.options[self.selected][0]
            if choice == "/logout" and line != choice:
                self.fill(choice)
                return
            line = choice
        self.fill("")
        self.index = len(self.history)
        if line == "/whale":
            self.action_whale()
            return
        if line == "/login":
            self.prompt.password = True
            self.prompt.placeholder = "Paste your Fish Audio API key"
            self.status()
            return
        if line.split(maxsplit=1)[0] == "/login":
            self.log_line("Type /login alone, then enter the key in the masked prompt.")
            return
        self.history.append(line)
        self.index = len(self.history)
        self.start(line)

    def start(self, line, *, key=None):
        self.job = self.run_worker(
            self.execute(line, key), name="studio", description="Fish Audio"
        )
        activity = self.query_one("#activity", Static)
        activity.display = True
        activity.update(
            "▂▅▇▃▆▂   "
            + {
                "/voices": "Looking up voices…",
                "/login": "Verifying API key…",
                "/logout": "Signing out…",
                "/play": "Playing audio…",
                "/transcribe": "Transcribing…",
            }.get(line.partition(" ")[0], "Generating speech…")
        )
        self.status()

    async def execute(self, line, key):
        try:
            if key is not None:
                self.log_line(await login(self.api, key, session_fallback=True), MINT)
                return
            await self.dispatch(line)
        except asyncio.CancelledError:
            self.log_line("Cancelled.")
        except (ValueError, OSError, httpx.HTTPError, KeyError, IndexError) as exc:
            self.log_line(f"×  {exc}", "#ffac92")

    def on_worker_state_changed(self, event: Worker.StateChanged):
        if event.worker is self.job and self.job.is_finished:
            self.job = None
            self.query_one("#activity").display = False
            self.menu()

    async def dispatch(self, line):
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        if cmd == "/quit":
            self.exit()
            return
        if cmd == "/clear":
            await self.query_one("#feed").remove_children()
            self.screen.remove_class("session")
            return
        self.log_line(line, ICE, request=True)
        if cmd == "/autoplay" and arg in ("on", "off"):
            self.autoplay = arg == "on"
            self.log_line("Autoplay " + arg, MINT)
            return
        if cmd == "/output" and arg in ("auto", "local", "browser"):
            await self.output.close()
            self.output.mode = arg
            self.log_line("Output · " + arg, MINT)
            return
        if cmd == "/logout" and not arg:
            await self.output.close()
            self.log_line(await asyncio.to_thread(logout, self.api), MINT)
            return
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
                self.voice, self.label = None, "Default voice"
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
            self.log_line(files[n - 1].name)
            await self.play_take(files[n - 1])
            return
        elif cmd == "/transcribe" and arg:
            self.log_line(await self.api.transcribe(Path(arg).expanduser()), "#68e3cc")
            return
        elif line.startswith("/"):
            if (
                cmd in ("/model", "/format", "/voice", "/autoplay", "/output")
                and not arg
            ):
                self.fill(cmd + " ")
            self.log_line(COMMANDS.get(cmd, "Unknown command. Type / to browse."))
            return
        else:
            path = await self.api.speak(
                line, self.voice, self.model, self.rate, destination(self.fmt)
            )
            self.log_line(
                f"✓  {path}  ·  {path.stat().st_size / 1024:.1f} KB  ·  ^P replay",
                "#68e3cc",
            )
            if self.autoplay:
                await self.play_take(path)
            return
        self.log_line(
            f"✓  {self.label}  ·  {self.model}  ·  {self.rate:g}×  ·  {self.fmt}",
            "#68e3cc",
        )
