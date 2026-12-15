import argparse
import asyncio
import sys
from getpass import getpass
from pathlib import Path

import httpx

from .api import MODELS, Fish, destination, model_id, speed
from .auth import load_key, login, logout
from .preferences import Voice


def main():
    parser = argparse.ArgumentParser(
        description="Launch Fish Audio Studio, or use a command below."
    )
    sub = parser.add_subparsers(dest="command")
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
        default=MODELS[0],
        help="Speech model (s3 selects s3-pro-free)",
    )
    say.add_argument("--speed", type=speed, default=1)
    say.add_argument(
        "--play",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Play speech after saving (default on)",
    )
    sub.add_parser("play", help="Play a saved recording").add_argument(
        "file", type=Path
    )
    voice = sub.add_parser(
        "voice", help="Show or save the voice shared with the studio"
    )
    voice.add_argument("id", nargs="?", help="Voice ID or default for Hannah")
    voices = sub.add_parser("voices", help="Find voices")
    voices.add_argument("query", nargs="?", default="")
    voices.add_argument("--mine", action="store_true")
    sub.add_parser("transcribe", help="Convert audio to text").add_argument(
        "file", type=Path
    )
    args = parser.parse_args()
    api = Fish("" if args.command in ("login", "logout", "voice") else load_key())
    if not args.command:
        from .studio import Studio

        Studio(api).run()
        return
    try:
        if args.command == "login":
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

            asyncio.run(play_once(args.file))
        elif args.command == "say":
            text = sys.stdin.read() if args.text == "-" else args.text
            path = asyncio.run(
                api.speak(
                    text,
                    (Voice.from_id(args.voice) if args.voice else Voice.load()).id,
                    args.model,
                    args.speed,
                    args.output or destination("mp3"),
                )
            )
            print(path, flush=True)
            if args.play:
                from .playback import play_once

                asyncio.run(play_once(path))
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
