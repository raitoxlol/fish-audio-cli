"""Terminal colors, compact whale mark and keyboard hints."""

from rich.text import Text

from .ocean import LOWER, UPPER

MINT = "#71efd5"
SKY = "#73c6ff"
ICE = "#e3f2ff"
MUTED = "#96aac4"
GOLD = "#ffca87"


def small_logo() -> Text:
    """A three-row version of the waveform for the session header."""
    lines = [Text() for _ in range(3)]
    for column in sorted({x for x, _, _ in UPPER}):
        for row, line in enumerate(lines):
            pixels = []
            for y in (188 + row * 54, 215 + row * 54):
                tone = next(
                    (
                        color
                        for bars, color in ((UPPER, ICE), (LOWER, MUTED))
                        for x, a, b in bars
                        if x == column and a - 8 <= y <= b + 8
                    ),
                    None,
                )
                pixels.append(tone)
            top, bottom = pixels
            if top and bottom:
                line.append("▀", style=f"{top} on {bottom}")
            elif top or bottom:
                line.append("▀" if top else "▄", style=top or bottom)
            else:
                line.append(" ")
            line.append(" ")
    lines[1].append("  Fish Audio", style=f"bold {ICE}")
    return Text("\n").join(lines)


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
