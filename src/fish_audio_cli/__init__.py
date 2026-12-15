import argparse
import asyncio
import sys
from getpass import getpass
from importlib.metadata import version
from pathlib import Path

import httpx

from .api import Fish, destination, speed
from .auth import load_key, login, logout
from .models import MODEL_NAMES, MODELS, billing, model_id
from .preferences import SpeechModel, Voice


def main():
    parser = argparse.ArgumentParser(
        description="Launch Fish Audio Studio, or use a command below."
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('fish-audio-cli')}"
    )
    sub = parser.add_subparsers(dest="command")
    check = sub.add_parser("doctor", help="Check playback without a Fish Audio account")
    check.add_argument("--play", action="store_true", help="Play a short test chime")
    sub.add_parser("login", help="Verify an API key and save it to the system keyring")
    sub.add_parser("status", help="Verify the current Fish Audio sign-in")
    sub.add_parser("logout", help="Remove the saved API key from this machine")
    say = sub.add_parser("say", help="Generate speech")
    say.add_argument("text", help="Script, or - for stdin")
    say.add_argument("-o", "--output", type=Path)
    say.add_argument("--voice", help="Override the saved voice ID for this take only")
    say.add_argument(
        "--model",
        type=model_id,
        choices=MODELS,
        help="Override the saved speech model for one take (s3 selects s3-pro-free)",
    )
    say.add_argument("--speed", type=speed, default=1)
    say.add_argument(
        "--play",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Play speech after saving (default on)",
    )
    play = sub.add_parser("play", help="Play a saved recording")
    play.add_argument("file", type=Path)
    for command in (say, play, check):
        command.add_argument(
            "--device",
            choices=("auto", "local", "mac"),
            default="auto",
            help="Audio output for this command (default auto)",
        )
    voice = sub.add_parser(
        "voice", help="Show or save the voice shared with the studio"
    )
    voice.add_argument("id", nargs="?", help="Voice ID or default for Hannah")
    model = sub.add_parser(
        "model", help="Show or save the model for the studio and say"
    )
    model.add_argument("name", nargs="*", help="Model ID or name, e.g. s3 pro")
    sub.add_parser("models", help="List speech models and the saved choice")
    voices = sub.add_parser("voices", help="Find voices")
    voices.add_argument("query", nargs="?", default="")
    voices.add_argument("--mine", action="store_true")
    sub.add_parser("transcribe", help="Convert audio to text").add_argument(
        "file", type=Path
    )
    args = parser.parse_args()
    offline = args.command in (
        "login",
        "logout",
        "voice",
        "model",
        "models",
        "play",
        "doctor",
    )
    api = Fish("" if offline else load_key())
    if not args.command:
        from .studio import Studio

        Studio(api).launch()
        return
    try:
        if args.command == "doctor":
            from .playback import doctor

            asyncio.run(doctor(args.device, args.play))
        elif args.command == "login":
            key = (
                getpass("Fish Audio API key: ")
                if sys.stdin.isatty()
                else sys.stdin.readline()
            )
            print(asyncio.run(login(api, key)))
        elif args.command == "logout":
            print(logout(api))
        elif args.command == "status":
            if not api.key:
                parser.exit(1, "Signed out · Run fish-audio login.\n")
            asyncio.run(api.verify())
            print("Signed in · Fish Audio verified your API key.")
        elif args.command == "play":
            from .playback import play_once

            asyncio.run(play_once(args.file, args.device))
        elif args.command == "say":
            text = sys.stdin.read() if args.text == "-" else args.text
            selected = args.model or SpeechModel.load().id
            path = asyncio.run(
                api.speak(
                    text,
                    (Voice.from_id(args.voice) if args.voice else Voice.load()).id,
                    selected,
                    args.speed,
                    args.output or destination("mp3", selected),
                )
            )
            print(path, flush=True)
            if args.play:
                from .playback import play_once

                asyncio.run(play_once(path, args.device))
        elif args.command in ("model", "models"):
            if args.command == "model" and args.name:
                selected = model_id(" ".join(args.name))
                SpeechModel(selected).save()
            else:
                selected = SpeechModel.load().id
            for identifier in MODELS if args.command == "models" else (selected,):
                mark = "✓" if identifier == selected else " "
                print(
                    f"{mark} {MODEL_NAMES[identifier]:12}  {identifier:16}  {billing(identifier)}"
                )
        elif args.command == "voice":
            if args.id:
                choice = Voice.from_id(args.id)
                choice.save()
            else:
                choice = Voice.load()
            print(f"{choice.name}  ·  {choice.id}")
        elif args.command == "voices":
            for identifier, title in asyncio.run(
                api.voices("--mine" if args.mine else args.query)
            ):
                print(identifier, title, sep="\t")
        else:
            print(asyncio.run(api.transcribe(args.file)))
    except (OSError, ValueError, httpx.HTTPError, KeyError) as exc:
        parser.exit(1, f"fish-audio · {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130)
