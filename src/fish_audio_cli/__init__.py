import argparse
import asyncio
import os
import sys
from pathlib import Path

import httpx

from .api import MODELS, Fish, destination, play, speed


def main():
    parser = argparse.ArgumentParser(
        description="Launch Fish Audio Studio, or use a command below."
    )
    sub = parser.add_subparsers(dest="command")
    say = sub.add_parser("say", help="Generate speech")
    say.add_argument("text", help="Script, or - for stdin")
    say.add_argument("-o", "--output", type=Path)
    say.add_argument("--voice")
    say.add_argument("--model", choices=MODELS, default=MODELS[0])
    say.add_argument("--speed", type=speed, default=1)
    say.add_argument("--play", action="store_true")
    voices = sub.add_parser("voices", help="Find voices")
    voices.add_argument("query", nargs="?", default="")
    voices.add_argument("--mine", action="store_true")
    sub.add_parser("transcribe", help="Convert audio to text").add_argument(
        "file", type=Path
    )
    args = parser.parse_args()
    api = Fish(os.getenv("FISH_API_KEY", "").strip())
    if not args.command:
        from .studio import Studio

        Studio(api).run()
        return
    try:
        if args.command == "say":
            text = sys.stdin.read() if args.text == "-" else args.text
            path = asyncio.run(
                api.speak(
                    text,
                    args.voice,
                    args.model,
                    args.speed,
                    args.output or destination("mp3"),
                )
            )
            print(path, flush=True)
            if args.play:
                asyncio.run(play(path))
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
