"""Terminal colors, compact whale mark and keyboard hints."""

from rich.text import Text

MINT = "#71efd5"
SKY = "#73c6ff"
ICE = "#e3f2ff"
MUTED = "#96aac4"
GOLD = "#ffca87"

# Two pixels per cell keep the aspect ratio close to square.
SEA = {
    "s": GOLD,
    "w": "#c5fbff",
    "a": "#6fe2ef",
    "b": "#51b5ff",
    "c": "#5983ed",
    "d": "#505cc2",
    "e": "#373f94",
    "k": "#111935",
    "p": "#ff9eab",
    "m": "#90cded",
}


def _blocks(top: str, bottom: str, colors: dict[str, str]) -> Text:
    line = Text()
    for a, b in zip(top, bottom, strict=True):
        upper, lower = colors.get(a), colors.get(b)
        if upper and lower == upper:
            line.append("█", style=upper)
        elif upper and lower:
            line.append("▀", style=f"{upper} on {lower}")
        elif upper:
            line.append("▀", style=upper)
        elif lower:
            line.append("▄", style=lower)
        else:
            line.append(" ")
    return line


def small_logo() -> Text:
    return Text("\n").join(
        [
            _blocks("  a a      ", "   a       ", SEA),
            _blocks(" aabbb  a a", "abkbbbb  bc", SEA).append(
                "  Fish Audio", style=f"bold {ICE}"
            ),
            _blocks("bbbpbbccc  ", " wwwwdc    ", SEA),
        ]
    )


def voice_settings(label: str, model: str, rate: float, fmt: str, width: int) -> Text:
    gap = "  ·  " if width >= 54 else "  "
    extra = Text.assemble(
        (gap, MUTED),
        (model, SKY),
        (gap, MUTED),
        (f"{rate:g}×", ICE),
        (gap, MUTED),
        (fmt.upper(), ICE),
    )
    if label == "Default voice" and width - extra.cell_len < len(label):
        label = "Default" if width - extra.cell_len >= 7 else "Auto"
    name = Text(label, style=f"bold {MINT}")
    name.truncate(max(1, width - extra.cell_len), overflow="ellipsis")
    name.append_text(extra)
    name.truncate(max(1, width), overflow="ellipsis")
    return name


def shortcuts(hints: list[tuple[str, str]], auth: Text, width: int) -> Text:
    result = Text()
    for key, action in hints:
        gap = "   " if result else ""
        if result.cell_len + len(gap + key + " " + action) > width - auth.cell_len - 2:
            continue
        result.append(gap).append(key, style=ICE).append(" " + action, style=MUTED)
    result.pad_right(max(0, width - result.cell_len - auth.cell_len))
    return result.append_text(auth)
