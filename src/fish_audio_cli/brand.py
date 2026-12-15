"""Rich text shared by the composer, recordings and command palette."""

from functools import lru_cache

from rich.text import Text

from .preferences import PALETTES

MINT = "#64f4d2"
SKY = "#6ebfff"
IRIS = "#bba5ff"
ICE = "#edf5ff"
MUTED = "#98adc9"
SLATE = "#566f95"
GOLD = "#ffd596"
CORAL = "#ff9d91"

# Left and right dot columns of a Braille cell, top to bottom.
DOTS = ((1, 2, 4, 64), (8, 16, 32, 128))

MODEL_NAMES = {
    "s3-pro-free": "S3 Free",
    "s3-pro": "S3 Pro",
    "drama-3": "Drama 3",
    "s2.1-pro-free": "S2.1 Free",
    "s2.1-pro": "S2.1 Pro",
    "s2-pro": "S2 Pro",
    "s1": "S1",
}


def model_color(model: str) -> str:
    if model == "drama-3":
        return IRIS
    return MINT if model.endswith("-free") else SKY


@lru_cache(maxsize=1024)
def gradient(colors: tuple[str, ...], position: float) -> tuple[int, ...]:
    location = min(1.0, max(0.0, position)) * (len(colors) - 1)
    left = min(int(location), len(colors) - 2)
    a, b = bytes.fromhex(colors[left][1:]), bytes.fromhex(colors[left + 1][1:])
    return tuple(
        round(x + (y - x) * (location - left)) for x, y in zip(a, b, strict=True)
    )


@lru_cache(maxsize=2048)
def spectrum(step: int, brightness=1.0, colors=PALETTES["Lagoon"]) -> str:
    """Quantize shared colors to limit the terminal traffic over SSH."""
    return "#" + "".join(
        f"{round(c * brightness):02x}" for c in gradient(colors, step / 32)
    )


def cropped(text: str, width: int, style: str) -> Text:
    line = Text(" ".join(text.split()), style=style)
    line.truncate(max(0, width), overflow="ellipsis")
    return line


def sides(left: Text, right: Text, width: int) -> Text:
    """Fit a status line using cell widths, including wide characters."""
    width = max(1, width)
    if right.cell_len + 3 > width:
        right = Text()
    left.truncate(width - right.cell_len - int(bool(right)), overflow="ellipsis")
    left.pad_right(width - left.cell_len - right.cell_len)
    return left.append_text(right)


def small_logo(colors=PALETTES["Lagoon"]) -> Text:
    mark = Text()
    for i, char in enumerate("⠙⠳⢸⢹⣸⣸⢸⢸⢻⢻⢻⢻⢹⠹"):
        mark.append(char, style=f"bold {spectrum(round(i * 32 / 13), colors=colors)}")
    return mark.append("  Fish Audio", style=f"bold {ICE}")


def voice_settings(label: str, model: str, rate: float, fmt: str, width: int) -> Text:
    gap = "  ·  " if width >= 50 else "  "
    extra = Text.assemble(
        (gap, SLATE),
        (MODEL_NAMES[model], model_color(model)),
        (gap, SLATE),
        (f"{rate:g}×", ICE),
        (gap, SLATE),
        (fmt.upper(), ICE),
    )
    name = cropped(label, max(1, width - extra.cell_len), f"bold {ICE}")
    name.append_text(extra)
    name.truncate(max(1, width), overflow="ellipsis")
    return name


def shortcuts(hints: list[tuple[str, str]], auth: Text, width: int) -> Text:
    result = Text()
    for key, action in hints:
        gap = "   " if result else ""
        item = Text.assemble(gap, (key, ICE), (" " + action, MUTED))
        if result.cell_len + item.cell_len + auth.cell_len + 2 <= width:
            result.append_text(item)
    return sides(result, auth, width)
