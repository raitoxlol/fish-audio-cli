"""Local speech and whale preferences. Never store the API key."""

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .models import DEFAULT_MODEL, MODELS


def config_dir() -> Path:
    return (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        / "fish-audio-cli"
    )


def _save(name, value):
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        part = Path(temp) / name
        with part.open("x", encoding="utf-8") as handle:
            json.dump(asdict(value), handle, indent=2)
            handle.write("\n")
        part.chmod(0o600)
        os.replace(part, folder / name)


def _load(name, kind):
    path = config_dir() / name
    try:
        return kind(**json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid settings in {path}.") from exc


@dataclass(frozen=True)
class SpeechModel:
    id: str = DEFAULT_MODEL

    def __post_init__(self):
        if self.id not in MODELS:
            raise ValueError("Unknown model. Choose one with /model.")

    @classmethod
    def load(cls):
        return _load("model.json", cls) or cls()

    def save(self):
        _save("model.json", self)


@dataclass(frozen=True)
class Voice:
    # Public voice listed in Fish Audio's developer quickstart.
    id: str = "9a9cf47702da476aa4629e2506d4a857"
    name: str = "Hannah"

    def __post_init__(self):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", self.id):
            raise ValueError("Choose a voice ID from /voices.")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Voice name is missing.")

    @classmethod
    def from_id(cls, value: str):
        if value in ("default", cls.id):
            return cls()
        return cls(
            value, value if len(value) < 16 else f"Voice {value[:6]}…{value[-4:]}"
        )

    @classmethod
    def load(cls):
        # Don't accidentally label another ID as Hannah if a file is incomplete.
        return _load("voice.json", lambda id, name: cls(id, name)) or cls()

    def save(self):
        _save("voice.json", self)


PALETTES = {
    "Lagoon": ("#5af9d1", "#4cc0ff", "#b49bff"),
    "Sunset": ("#ffe990", "#ff9760", "#ff5387", "#be86ff"),
    "Orchid": ("#ffc7f3", "#ec75ff", "#9b7bff", "#77ceff"),
    "Kelp": ("#e8ff97", "#62f692", "#22dbcb", "#58aaff"),
    "Ember": ("#ff6c4f", "#ffb744", "#fff1af"),
    "Glacier": ("#90bdff", "#e5fbff", "#82fcff"),
    "Pearl": ("#f2fcff", "#c4d4ec", "#f7faff"),
}
FINISHES = ("Sharp", "Glass", "Dots")


def parse_colors(value: str) -> tuple[str, ...]:
    stops = value.replace(",", " ").split()
    if not 2 <= len(stops) <= 5:
        raise ValueError("Use 2 to 5 colors, e.g. #ff7766 #9966ff.")
    result = []
    for color in stops:
        code = color.removeprefix("#").lower()
        if not re.fullmatch(r"[0-9a-f]{3}([0-9a-f]{3})?", code):
            raise ValueError("Use hex colors like #fc8 or #ffcc88.")
        result.append("#" + ("".join(c * 2 for c in code) if len(code) == 3 else code))
    return tuple(result)


@dataclass(frozen=True)
class WhaleStyle:
    colors: tuple[str, ...] = PALETTES["Lagoon"]
    finish: str = FINISHES[0]
    waves: bool = True
    stars: bool = True
    custom: tuple[str, ...] | None = None

    def __post_init__(self):
        if self.finish not in FINISHES or not all(
            isinstance(v, bool) for v in (self.waves, self.stars)
        ):
            raise ValueError("Invalid whale appearance.")
        object.__setattr__(self, "colors", parse_colors(" ".join(self.colors)))
        # Keep the last personal gradient in the picker when using a preset.
        if self.colors not in PALETTES.values():
            object.__setattr__(self, "custom", self.colors)
        elif self.custom is not None:
            object.__setattr__(self, "custom", parse_colors(" ".join(self.custom)))

    @property
    def name(self):
        return next(
            (name for name, colors in PALETTES.items() if colors == self.colors),
            "Custom",
        )

    @classmethod
    def load(cls):
        return _load("whale.json", cls) or DEFAULT_LOOK

    def save(self):
        _save("whale.json", self)


DEFAULT_LOOK = WhaleStyle()
