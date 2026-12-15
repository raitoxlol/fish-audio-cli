"""Command names, completions and descriptions shown in the studio."""

from .api import FORMATS
from .models import billing, model_choices
from .preferences import Voice

COMMANDS = {
    "/model": "Save a speech model for studio and say",
    "/voices": "Find voices by name or --mine",
    "/voice": "Remember a voice by number, ID or default",
    "/speed": "Speaking rate from 0.5 to 2",
    "/format": "Choose MP3, WAV or Opus",
    "/takes": "Browse recordings and compare takes",
    "/play": "Play the newest take or /play 2",
    "/compare": "Play two takes in sequence · /compare 2 1",
    "/edit": "Edit the previous script",
    "/again": "Generate the last script with current settings",
    "/autoplay": "Play new takes automatically",
    "/output": "Route sound to this host or a paired Mac",
    "/transcribe": "Transcribe a local audio file",
    "/whale": "Open the full-screen whale camera",
    "/theme": "Whale style · presets or 2–5 hex colors",
    "/login": "Sign in with an API key",
    "/logout": "Remove the saved API key",
    "/help": "Shortcuts, audio output and sound check",
    "/clear": "Return to the welcome screen",
    "/quit": "Exit studio",
}

CHOICES = {
    "/format": dict(
        zip(
            FORMATS,
            ("Compact audio", "Uncompressed audio", "Efficient speech audio"),
            strict=True,
        )
    ),
    "/autoplay": {"on": "Play after saving", "off": "Save quietly"},
    "/output": {
        "auto": "Follow this session",
        "local": "Play on this host",
        "mac": "Play on the paired Mac",
    },
    "/speed": {"1": "Natural", "0.85": "Measured", "1.15": "Brisk", "1.5": "Fast"},
}


def completions(value, results):
    cmd, separator, arg = value.partition(" ")
    if not separator:
        return [(name, desc) for name, desc in COMMANDS.items() if name.startswith(cmd)]
    if cmd == "/model":
        return [(f"/model {model}", billing(model)) for model in model_choices(arg)]
    if cmd == "/voice":
        choices = {
            str(i): f"{title}  ·  {voice_id}"
            for i, (voice_id, title) in enumerate(results, 1)
        }
        choices["default"] = f"{Voice.name}  ·  Studio default"
    else:
        choices = CHOICES.get(cmd, {})
    return [
        (cmd + " " + option, label)
        for option, label in choices.items()
        if option.startswith(arg)
    ]
