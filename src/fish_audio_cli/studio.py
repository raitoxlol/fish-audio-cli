"""Keyboard-first Fish Audio studio."""

import asyncio
from pathlib import Path
from typing import ClassVar

import httpx
from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, Static
from textual.worker import Worker

from .api import FORMATS, MODELS, destination, model_id, speed
from .appearance import Appearance, custom_look
from .auth import login, logout
from .brand import (
    CORAL,
    GOLD,
    ICE,
    MINT,
    MODEL_NAMES,
    MUTED,
    SKY,
    SLATE,
    cropped,
    model_color,
    shortcuts,
    sides,
    small_logo,
    voice_settings,
)
from .commands import CHOICES, COMMANDS, completions
from .library import Editor, Library
from .playback import Output
from .player import TakeCard
from .preferences import DEFAULT_LOOK, Voice, WhaleStyle
from .scene import Cinema, WhaleView
from .takes import Take, recordings

PLACEHOLDER = "What should we say?"


class Prompt(Input):
    async def _on_key(self, event: events.Key):
        if event.key in ("up", "down", "tab"):
            event.stop()
            event.prevent_default()
            self.app.navigate(event.key)
        else:
            await super()._on_key(event)

    def _on_paste(self, event: events.Paste):
        # Input only takes the first line. Hand off full paragraphs to TextArea.
        if (
            not self.password
            and len(event.text.splitlines()) > 1
            and not self.value.startswith("/")
        ):
            event.stop()
            event.prevent_default()
            left, right = sorted(self.selection)
            self.app.edit(self.value[:left] + event.text + self.value[right:])
        else:
            super()._on_paste(event)


class Studio(App):
    TITLE = "Fish Audio Studio"
    ENABLE_COMMAND_PALETTE = False
    CSS_PATH = "studio.tcss"
    BINDINGS: ClassVar = [
        ("escape", "cancel", "Cancel"),
        ("f2", "whale", "Whale camera"),
        ("f3", "motion", "Pause or resume whale"),
        ("f4", "appearance", "Whale style"),
        ("ctrl+p", "replay", "Play"),
        ("ctrl+t", "takes", "Takes"),
        ("ctrl+g", "editor", "Script editor"),
        ("ctrl+o", "models", "Models"),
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
        self.startup_warnings = []
        try:
            saved = Voice.load()
        except (ValueError, OSError) as exc:
            saved = Voice()
            self.startup_warnings.append(f"{exc} Using {saved.name}.")
        self.voice, self.label = saved.id, saved.name
        try:
            self.look = WhaleStyle.load()
        except (ValueError, OSError) as exc:
            self.look = DEFAULT_LOOK
            self.startup_warnings.append(f"{exc} Using {self.look.name}.")
        self.rate = 1
        self.fmt = "mp3"
        self.results = []
        self.history = []
        self.index = 0
        self.draft = ""
        self.model_draft = ""
        self.options = []
        self.selected = 0
        self.job = None
        self.session: dict[Path, Take] = {}
        self.take_count = 0
        self.script = ""
        self.active_card = None
        self.prompt = Prompt(placeholder=PLACEHOLDER, select_on_focus=False)

    def compose(self) -> ComposeResult:
        with Vertical(id="stage"):
            yield WhaleView(id="logo", look=self.look)
            yield Static(id="mast")
            with VerticalScroll(id="feed", can_focus=False):
                yield WhaleView(id="monitor", monitor=True, look=self.look)
            with Vertical(id="dock"):
                yield Static(id="palette")
                yield Static(id="activity")
                with Vertical(id="composer"):
                    with Horizontal(id="entry"):
                        yield Static("❯", id="chevron")
                        yield self.prompt
                        yield Static(id="enter-hint")
                    yield Static(id="settings")
                yield Static(id="keys")

    def on_mount(self):
        self.workbench = self.screen
        self.monitor = self.workbench.query_one("#monitor", WhaleView)
        self.saved_takes()
        self.workbench.query_one("#activity").display = False
        self.workbench.query_one("#feed").anchor()
        self.prompt.focus()
        self.resize_studio()
        self.menu()
        self.timer = self.set_interval(1 / 15, self.tick, pause=True)
        for warning in self.startup_warnings:
            self.notify(warning, severity="warning", markup=False)

    def tick(self):
        if self.active_card and self.active_card.is_mounted:
            self.active_card.draw()
            if isinstance(self.screen, Cinema):
                self.screen.track(self.active_card)
            else:
                self.monitor.levels = (
                    self.active_card.levels() if not self.monitor.paused else ()
                )

    @property
    def ready(self):
        return (
            not self.job
            and not self.prompt.password
            and not isinstance(self.screen, ModalScreen)
        )

    def action_motion(self):
        if isinstance(self.screen, ModalScreen):
            return
        home = self.workbench.query_one("#logo", WhaleView)
        self.monitor.paused = home.paused = not home.paused
        home.draw()
        self.monitor.draw()

    def action_whale(self):
        if self.ready or (self.active_card and self.screen is self.workbench):
            self.push_screen(
                Cinema(self.workbench.query_one("#logo", WhaleView)), self.back
            )

    def action_appearance(self):
        if self.prompt.password or (
            self.screen is not self.workbench and not isinstance(self.screen, Cinema)
        ):
            return
        self.push_screen(
            Appearance(self.workbench.query_one("#logo", WhaleView)), self.apply_look
        )

    def apply_look(self, look):
        if look is not None:
            self.look = look
            for view in self.workbench.query(WhaleView):
                view.look = look
                view.draw()
            if isinstance(self.screen, Cinema):
                self.screen.view.look = look
                self.screen.view.draw()
            self.status()
        if isinstance(self.screen, Cinema):
            # A take may have ended while the appearance screen covered the player.
            self.screen.track(self.active_card)
        elif self.screen is self.workbench:
            self.back()

    def back(self, _result=None):
        self.monitor.paused = self.workbench.query_one("#logo", WhaleView).paused
        self.resize_studio()
        self.prompt.focus()

    def on_resize(self):
        if (
            self.is_mounted
            and not isinstance(self.screen, ModalScreen)
            and self.query("#stage")
        ):
            self.call_after_refresh(self.resize_studio)

    def resize_studio(self):
        self.workbench.set_class(
            self.size.height < 21 or self.size.width < 54, "compact"
        )
        self.draw_menu()
        for card in self.query(TakeCard):
            card.draw()

    @property
    def compact(self):
        return self.workbench.has_class("compact")

    @property
    def dock_width(self):
        return min(110, self.size.width) - (2 if self.compact else 4)

    def status(self):
        width = self.dock_width
        secret = self.prompt.password
        composer = self.workbench.query_one("#composer")
        composer.set_class(secret, "secret")
        self.workbench.query_one("#chevron", Static).update("◆" if secret else "❯")
        hint = Text()
        if not secret and not self.job and not self.compact and width >= 65:
            command = self.prompt.value.startswith("/")
            if self.prompt.value and not command and width > 78:
                hint.append(f"{len(self.prompt.value)} chars   ", style=MUTED)
            hint.append(
                "↵ Choose" if command else "↵ Generate",
                style=SKY if self.prompt.value else MUTED,
            )
        self.workbench.query_one("#enter-hint", Static).update(hint)
        if secret:
            settings = Text("fish.audio/app/api-keys", style=GOLD)
            if width >= 62:
                settings.append("   ·   Saves to system keyring", style=MUTED)
        else:
            available = width - (2 if self.compact else 9)
            auto = Text()
            if available > 53:
                auto.append(
                    "▶ Autoplay" if self.autoplay else "Auto off",
                    style=MINT if self.autoplay else MUTED,
                )
                if self.output.mode != "auto" and available > 63:
                    auto.append("  ·  " + self.output.mode.capitalize(), style=MUTED)
            settings = sides(
                voice_settings(
                    self.label,
                    self.model,
                    self.rate,
                    self.fmt,
                    available - auto.cell_len - 1,
                ),
                auto,
                available,
            )
        self.workbench.query_one("#settings", Static).update(settings)
        brand = (
            Text("≋  Fish Audio", style=f"bold {MINT}")
            if self.compact
            else small_logo(self.look.colors)
        )
        if width > 56 and not self.compact:
            brand.append("  /  ", style=SLATE).append("Studio", style=MUTED)
        takes = Text()
        if width > 36:
            takes.append("ctrl+t ", style=ICE).append("Takes", style=MUTED)
            if self.take_count:
                takes.append(f"  {self.take_count:02}", style=MINT)
        self.workbench.query_one("#mast", Static).update(
            sides(brand, takes, width - (0 if self.compact else 2))
        )
        right = Text()
        if self.job or secret:
            hints = [("esc", "cancel")]
            if self.active_card:
                hints.append(("f2", "whale"))
        elif self.options:
            hints = [
                ("↑↓", "select"),
                ("enter", "choose"),
                ("tab", "complete"),
                ("esc", "close"),
            ]
            right.append(f"{self.selected + 1}/{len(self.options)}", style=MUTED)
        else:
            hints = [("/", "commands")]
            if self.workbench.has_class("session"):
                hints += [
                    ("ctrl+p", "replay"),
                    ("ctrl+o", "model"),
                    ("ctrl+g", "edit"),
                    ("f4", "style"),
                ]
            else:
                hints += [
                    ("ctrl+t", "takes"),
                    ("f2", "whale"),
                    ("f4", "style"),
                    ("ctrl+g", "editor"),
                ]
            hints.append(("ctrl+q", "quit"))
            if self.api.key:
                right.append("● ", style=MINT).append("Signed in", style=MUTED)
            else:
                right.append("/login", style=GOLD)
                if width > 52:
                    right.append(" sign in", style=MUTED)
        self.workbench.query_one("#keys", Static).update(
            shortcuts(hints, right, width - (0 if self.compact else 2))
        )

    def present(self, item: Static):
        self.workbench.add_class("session")
        self.workbench.query_one("#logo").display = False
        feed = self.workbench.query_one("#feed", VerticalScroll)
        feed.mount(item)
        feed.scroll_end(animate=False)
        self.status()

    def log_line(self, message, color=MUTED):
        self.present(Static(Text(message, style=color), classes="notice"))

    @on(Input.Changed, "Prompt")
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
            self.options = completions(value, self.results)
            if value == "/model ":
                self.selected = MODELS.index(self.model)
        self.draw_menu()

    def draw_menu(self):
        palette = self.workbench.query_one("#palette", Static)
        palette.display = bool(self.options)
        rows = min(
            7, max(1, self.size.height - (7 if self.compact else 15)), len(self.options)
        )
        space = self.size.height - (4 if self.compact else 10)
        if rows:
            space -= rows + (0 if self.compact else 2)
        logo = self.workbench.query_one("#logo")
        logo.display = not self.workbench.has_class("session")
        logo.styles.height = max(1, min(space, 31))
        start = min(max(0, self.selected - rows // 2), len(self.options) - rows)
        width = self.dock_width - (1 if self.compact else 3)
        lines = []
        for i in range(start, start + rows):
            cmd, desc = self.options[i]
            selected = i == self.selected
            line = Text(" › " if selected else "   ", style=MINT)
            if cmd.startswith("/model "):
                model = cmd.split()[1]
                line.append(
                    f"{MODEL_NAMES[model]:15}", style=f"bold {model_color(model)}"
                )
                if width > 46:
                    line.append(f"{model:20}", style=MUTED)
                line.append(desc, style=ICE if selected else MUTED)
                if model == self.model:
                    line.append("   ✓", style=MINT)
            else:
                line.append(f"{cmd:18}", style=f"bold {MINT}" if selected else ICE)
                line.append_text(cropped(desc, width, ICE if selected else MUTED))
            line.truncate(max(1, width), overflow="ellipsis", pad=True)
            if selected:
                line.stylize("on #1e3850")
            lines.append(line)
        palette.update(Text("\n").join(lines))
        self.status()

    def navigate(self, key):
        if self.prompt.password:
            return
        if self.options:
            if key == "tab":
                command = self.options[self.selected][0]
                self.fill(
                    command if command == "/login" or " " in command else command + " "
                )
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
        self.workbench.query_one("#feed").scroll_page_up()

    def action_newer(self):
        self.workbench.query_one("#feed").scroll_page_down()

    def action_cancel(self):
        if self.job:
            self.job.cancel()
        else:
            self.fill(self.model_draft)
            self.model_draft = ""
            self.prompt.password = False
            self.prompt.placeholder = PLACEHOLDER
            self.index = len(self.history)
            self.status()

    def action_replay(self):
        if self.active_card and self.active_card.route:
            self.job.cancel()
        elif self.ready or (isinstance(self.screen, Cinema) and not self.job):
            self.start("/play")

    def action_models(self):
        if self.ready and not self.prompt.value.startswith("/"):
            self.model_draft = self.prompt.value
            self.fill("/model ")

    def saved_takes(self):
        takes = recordings(self.session)
        self.take_count = len(takes)
        return takes

    def action_takes(self):
        if self.ready:
            takes = self.saved_takes()
            if takes:
                self.push_screen(Library(takes), self.library_closed)
            else:
                self.log_line(
                    "No takes yet. Enter a script to make your first recording."
                )

    def library_closed(self, result):
        self.back()
        if result:
            action, queue = result
            if action == "edit":
                self.edit(queue[0].text)
            else:
                self.start("/play", queue=queue)

    def action_editor(self):
        self.edit(self.prompt.value or self.script)

    def edit(self, script):
        if not self.prompt.password and self.screen is self.workbench:
            self.push_screen(Editor(script, self.model), self.editor_closed)

    def editor_closed(self, script):
        self.back()
        if script:
            self.fill("")
            self.start(script, literal=True)

    @on(Input.Submitted, "Prompt")
    def submit(self):
        if self.job:
            return
        line = self.prompt.value.strip()
        if not line:
            return
        if self.prompt.password:
            if not line.isascii() or any(c.isspace() for c in line):
                self.log_line("Invalid key format.", GOLD)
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
            if choice in ("/logout", "/again") and line != choice:
                self.fill(choice)
                return
            line = choice
        self.fill(self.model_draft)
        self.model_draft = ""
        self.index = len(self.history)
        if line == "/whale":
            self.action_whale()
            return
        if line in ("/theme", "/gradient"):
            self.action_appearance()
            return
        if line == "/login":
            self.fill("")
            self.prompt.password = True
            self.prompt.placeholder = "Paste your Fish Audio API key"
            self.status()
            return
        if line.split(maxsplit=1)[0] == "/login":
            self.log_line("Type /login alone, then enter the key in the masked prompt.")
            return
        if line in CHOICES or line == "/voice":
            self.fill(line + " ")
            return
        if line == "/takes":
            self.action_takes()
            return
        if line == "/edit":
            self.edit(self.script)
            return
        self.history.append(line)
        self.index = len(self.history)
        self.start(line)

    def start(self, line, *, key=None, queue=None, literal=False):
        self.job = self.run_worker(
            self.execute(line, key, queue, literal),
            name="studio",
            description="Fish Audio",
        )
        message = (
            None
            if literal
            else {
                "/voices": "Finding voices…",
                "/login": "Verifying API key…",
                "/logout": "Signing out…",
                "/transcribe": "Transcribing…",
            }.get(line.partition(" ")[0])
        )
        if message:
            activity = self.workbench.query_one("#activity", Static)
            activity.display = True
            activity.update(message)
        self.status()

    async def execute(self, line, key, queue, literal):
        try:
            if key is not None:
                self.log_line(await login(self.api, key, session_fallback=True), MINT)
            elif queue:
                await self.audition(queue)
            elif literal or not line.startswith("/"):
                await self.generate(line)
            else:
                await self.dispatch(line)
        except asyncio.CancelledError:
            self.log_line("Stopped.")
            raise
        except (ValueError, OSError, httpx.HTTPError, KeyError, IndexError) as exc:
            self.log_line(f"×  {exc}", CORAL)
            if isinstance(self.screen, Cinema):
                self.notify(str(exc), severity="error", markup=False)

    def on_worker_state_changed(self, event: Worker.StateChanged):
        if event.worker is self.job and self.job.is_finished:
            self.job = None
            self.workbench.query_one("#activity").display = False
            self.menu()

    async def generate(self, text: str):
        self.script = text
        take = Take(destination(self.fmt), text, self.model, self.label, self.rate)
        card = TakeCard(take, generating=True)
        self.present(card)
        self.active_card = card
        self.status()
        self.timer.resume()
        try:
            take.path = await self.api.speak(
                text, self.voice, self.model, self.rate, take.path
            )
            self.session[take.path] = take
            self.take_count += 1
        finally:
            self.timer.pause()
            self.active_card = None
            if take.path not in self.session:
                await card.remove()
        card.generating = False
        card.draw()
        await take.analyze()
        card.draw()
        self.workbench.query_one("#feed").scroll_end(animate=False)
        if self.autoplay:
            await self.play_take(card)

    async def play_take(self, card):
        self.active_card = card
        self.status()
        self.timer.resume()
        try:
            await self.output.send(card.take.path, card.playing)
        finally:
            self.timer.pause()
            self.active_card = None
            self.monitor.levels = ()
            if isinstance(self.screen, Cinema):
                self.screen.track(None)
            card.playing("")

    async def audition(self, takes):
        feed = self.workbench.query_one("#feed", VerticalScroll)
        last = feed.children[-1]
        if (
            len(takes) == 1
            and isinstance(last, TakeCard)
            and not last.badge
            and last.take.path == takes[0].path
        ):
            feed.scroll_end(animate=False)
            await self.play_take(last)
            return
        for index, take in enumerate(takes):
            await take.analyze()
            card = TakeCard(take, badge="AB"[index] if len(takes) == 2 else "")
            self.present(card)
            await self.play_take(card)

    async def dispatch(self, line):
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        if cmd == "/quit":
            self.exit()
            return
        if cmd in ("/theme", "/gradient"):
            look = custom_look(self.look, arg)
            look.save()
            self.apply_look(look)
            return
        if cmd == "/clear":
            await self.workbench.query_one("#feed").remove_children(Static)
            self.workbench.remove_class("session")
            return
        if cmd == "/autoplay" and arg in ("on", "off"):
            self.autoplay = arg == "on"
            self.log_line("Autoplay " + arg, MINT)
            return
        if cmd == "/output" and arg in ("auto", "local", "mac"):
            self.output.mode = arg
            self.log_line("Output · " + arg, MINT)
            return
        if cmd == "/logout" and not arg:
            self.log_line(await asyncio.to_thread(logout, self.api), MINT)
            return
        if cmd == "/voices":
            self.results = await self.api.voices(arg)
            if self.results and not self.prompt.value:
                self.fill("/voice ")
            else:
                self.log_line(
                    "Type /voice to choose a result." if self.results else "No matches."
                )
            return
        if cmd == "/voice" and arg:
            if arg.isdigit() and len(arg) < 4:
                if not 1 <= int(arg) <= len(self.results):
                    raise ValueError("Choose a number from /voices.")
                choice = Voice(*self.results[int(arg) - 1])
            else:
                choice = Voice.from_id(arg)
            choice.save()
            self.voice, self.label = choice.id, choice.name
            self.log_line("Voice saved  ·  " + self.label, MINT)
        elif cmd == "/model" and model_id(arg) in MODELS:
            self.model = model_id(arg)
            self.log_line(
                "Model  ·  " + MODEL_NAMES[self.model], model_color(self.model)
            )
        elif cmd == "/format" and arg in FORMATS:
            self.fmt = arg
            self.log_line("Format  ·  " + self.fmt.upper(), MINT)
        elif cmd == "/speed" and arg:
            self.rate = speed(arg)
            self.log_line(f"Speed  ·  {self.rate:g}×", MINT)
        elif cmd in ("/play", "/compare"):
            files = self.saved_takes()
            indices = (arg or ("2 1" if cmd == "/compare" else "1")).split()
            if len(indices) != (2 if cmd == "/compare" else 1) or not all(
                value.isdecimal() and 1 <= int(value) <= len(files) for value in indices
            ):
                raise ValueError(
                    "Use /compare 2 1 with two saved takes."
                    if cmd == "/compare"
                    else "Choose a recording from /takes."
                )
            await self.audition([files[int(n) - 1] for n in indices])
        elif cmd == "/again" and not arg:
            if not self.script:
                raise ValueError("Enter a script first.")
            await self.generate(self.script)
        elif cmd == "/transcribe" and arg:
            self.log_line(await self.api.transcribe(Path(arg).expanduser()), MINT)
        else:
            self.log_line(COMMANDS.get(cmd, "Unknown command. Type / to browse."))
