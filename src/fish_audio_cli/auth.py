"""Keep Fish Audio credentials in the desktop Secret Service on Linux."""

import asyncio
import os
import subprocess

from .api import Fish

_ATTRIBUTES = ("service", "fish-audio-cli", "account", "api-key")


def _keyring(*args: str, value: str = "") -> str:
    # secret-tool reads a value from stdin. Never pass the key in process arguments.
    try:
        result = subprocess.run(
            ["secret-tool", *args, *_ATTRIBUTES],
            input=value,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise OSError("Couldn't access the system keyring.") from error
    return result.stdout.strip()


def load_key() -> str:
    override = os.getenv("FISH_API_KEY", "").strip()
    if override:
        return override
    try:
        return _keyring("lookup")
    except OSError:
        return ""


async def login(api: Fish, key: str, *, session_fallback: bool = False) -> str:
    key = key.strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError("Enter a Fish Audio API key without spaces.")
    candidate = Fish(key, api.transport)
    await candidate.verify()
    try:
        await asyncio.to_thread(
            _keyring, "store", "--label=Fish Audio Studio", value=key
        )
    except OSError:
        if not session_fallback:
            raise
        api.key = key
        return "Signed in for this session only · System keyring unavailable."
    api.key = key
    return "Signed in · Saved to the system keyring." + _override_note()


def logout(api: Fish) -> str:
    try:
        _keyring("clear")
    except OSError:
        if not api.key:
            raise
        api.key = ""
        return (
            "Signed out of this session. Couldn't clear the system keyring."
            + _override_note()
        )
    api.key = ""
    return "Signed out · Removed the saved key." + _override_note()


def _override_note() -> str:
    if os.getenv("FISH_API_KEY", "").strip():
        return " FISH_API_KEY takes precedence on the next launch."
    return ""
