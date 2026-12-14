# Fish Audio Studio

![Fish Audio Studio with its 3D whale and speech prompt](docs/studio.png)

A terminal workspace for writing and auditioning speech. Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). Run `uv run fish-audio` from this checkout. For a standalone install, use `uv tool install .`.

1. Open `fish-audio`. Enter `/login`, press Enter, then paste a [Fish Audio API key](https://fish.audio/app/api-keys) into the masked prompt. The app verifies the key and remembers it in the system keyring.
2. Type a line and press Enter. Fish Audio receives the text and generates an MP3 using the default voice and `s3-pro-free`. Other models and transcription may consume API credit. See [Fish Audio's quickstart](https://docs.fish.audio/developer-guide/getting-started/quickstart).
3. New takes play automatically. Press Ctrl+P to replay. Files stay in `./takes` under the launch directory.

## Playback over SSH

When the host only has Dummy Output, the studio prints a private listening link. Open it on your phone or computer on the same Tailscale network. Tap Play if the browser asks, then leave the tab open. The next take replaces the current one and plays in the same tab. Use `/play` to get the link again.

Anyone with the link and network access can hear the selected take and subsequent playback in this session. The listener serves only the current audio buffer and the player. Change output, log out or quit to close the link. Without Tailscale the listener binds to loopback, which can be reached through SSH local port forwarding.

With an available audio output, the app plays locally via mpv, ffplay or afplay. Use `/output browser` to listen on a different device or `/output local` to force playback on the host. Use `/autoplay off` to save silently and `/autoplay on` to resume.

## Whale camera

The welcome screen pans across a 3D rendering of the [Fish Audio](https://fish.audio/) waveform logo. Full-screen mode orbits the mark every 16 seconds. Both views render locally using Unicode half blocks. Use a true-color terminal for the gradients. The camera works without an API key or GPU.

- **F2** or `/whale` opens the full-screen view. The draft stays in the studio.
- **← / →** orbit the whale. **↑ / ↓** tilt the camera. **Space** pauses or resumes motion. You can still steer while paused.
- **Esc** or **F2** returns to the studio. Pause first to keep your chosen angle. **F3** pauses or resumes motion from the welcome screen.

## Studio commands

Type `/` to browse commands. Use arrows to select, Tab to complete and Enter to run. Outside the menu, arrows recall session history. Page Up and Page Down scroll, Esc cancels or clears the prompt, and Ctrl+Q quits.

| Command | Action |
| --- | --- |
| `/voices River` or `/voices --mine` | Search up to eight results and choose with the arrow keys |
| `/voice 2` | Select a result by number. Also accepts a model ID or `default` |
| `/model` | Choose the speech engine |
| `/speed 1.15` | Set speaking rate from 0.5 to 2 |
| `/format wav` | Choose MP3, WAV or Opus |
| `/takes`, `/play 2` | List the latest 20 takes or play one by recency |
| `/autoplay off` | Disable automatic playback for this session |
| `/output auto` | Choose auto, local or browser playback |
| `/transcribe ./meeting.wav` | Upload an audio file to Fish Audio and display the transcript |
| `/clear` | Return to the whale welcome screen and keep history and files |

## Sign-in

Both the studio and the shell commands use the same key. On Linux, saved sign-in requires `secret-tool` and an unlocked Secret Service keyring. If the keyring is unavailable, the studio keeps the key for this session only. For other systems and headless use, `FISH_API_KEY` takes precedence on launch.

- `fish-audio login` prompts for a key and verifies it with [Fish Audio](https://docs.fish.audio/api-reference/endpoint/apikey/get-self-api-key) before saving. An invalid key leaves the previous login intact.
- `fish-audio status` checks authentication without requesting speech.
- `fish-audio logout` or `/logout` removes the saved key locally. To revoke a key, visit [API Keys](https://fish.audio/app/api-keys).

## Shell commands

After sign-in, run these directly. For multiline scripts, use stdin. The output extension selects the format. Existing files are preserved. The shell commands `say` and `play` use a one-time player when no audio output is available. Open the link within two minutes. For scripts use `--no-play` to exit after saving.

```sh
fish-audio voices --mine
fish-audio say "Welcome back." --speed 0.95
fish-audio say - -o narration.wav --no-play < script.txt
fish-audio play narration.wav
fish-audio transcribe narration.wav > transcript.txt
```

## Development

Run `uv run pytest`, `uv run ruff check` and `uv build`. Tests use mock HTTP responses and headless terminal input. They require no account or API credit.
