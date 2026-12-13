"""Pixel lettering and a little blue whale, drawn with terminal half blocks."""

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
WHALE = (
    "        aa      a             ",
    "      aw  a    aa      s      ",
    "         w a a        sws     ",
    "    a      a a         s      ",
    "            a                 ",
    "         aaaaaaaa           aa",
    "      aaawwwwwbaaaa     a  aab",
    "    aawwwbbbbbbbbbaa   abbaabb",
    "   awabbbbbbbbbbbbbba   bbbbc ",
    "  abbbbbbbbbbbbbbbbbbb   bcc  ",
    "  abbbbbbbbbbbbbbbbbbbb bbc   ",
    " abbbbbkwbbbbbbbbbbbbbbbccc   ",
    " bbbbbkkkwbbbbbbbbbbbbcccc    ",
    " bbbbbbkkbbbbbccccccccccc     ",
    " cckbbkbbpppcbbbccddddd       ",
    "  cwkkwwccccccbbbccdd         ",
    "   cwwwwwwwcccbbbcdd          ",
    "     mwwwwwwmddbbccd    a     ",
    "       mmmmmmdddcddd  bbb     ",
    "  bb      ccc      c      bb  ",
    "      cc       dddddd         ",
    "                              ",
)

FONT = {
    "F": (
        "#####",
        "#####",
        "##...",
        "####.",
        "####.",
        "##...",
        "##...",
        "##...",
        "##...",
    ),
    "i": ("##", "##", "..", "##", "##", "##", "##", "##", "##"),
    "s": ("....", "....", "....", ".###", "##..", "###.", ".###", "..##", "###."),
    "h": (
        "##...",
        "##...",
        "##...",
        "####.",
        "#####",
        "##.##",
        "##.##",
        "##.##",
        "##.##",
    ),
    "A": (
        ".###.",
        "#####",
        "##.##",
        "##.##",
        "#####",
        "#####",
        "##.##",
        "##.##",
        "##.##",
    ),
    "u": (
        ".....",
        ".....",
        ".....",
        "##.##",
        "##.##",
        "##.##",
        "##.##",
        "#####",
        ".####",
    ),
    "d": (
        "...##",
        "...##",
        "...##",
        ".####",
        "#####",
        "##.##",
        "##.##",
        "#####",
        ".####",
    ),
    "o": (
        ".....",
        ".....",
        ".....",
        ".###.",
        "#####",
        "##.##",
        "##.##",
        "#####",
        ".###.",
    ),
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


def wordmark() -> list[Text]:
    result = []
    for word, shades in [
        ("Fish", ["#f2faff", "#e2f1ff", "#cfe7ff", "#b7d5f4", "#a3bfdf"]),
        ("Audio", ["#94fbe0", "#76eadf", "#68d8ed", "#62c3f7", "#71acff"]),
    ]:
        rows = [".".join(FONT[c][i] for c in word) for i in range(9)]
        rows.append("." * len(rows[0]))
        for i, ink in enumerate(shades):
            pixels = _blocks(rows[2 * i], rows[2 * i + 1], {"#": ink})
            if word == "Fish":
                result.append(pixels)
            else:
                result[i].append("   ").append_text(pixels)
    return result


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


def logo(width: int, height: int, *, blink: bool = False) -> Text:
    pixels = list(WHALE)
    if blink:
        pixels[11] = pixels[11].replace("kw", "bb")
        pixels[12] = pixels[12].replace("kkkw", "bbbb")
        pixels[13] = pixels[13].replace("bkkb", "kkkk")
    whale = [_blocks(a, b, SEA) for a, b in zip(pixels[::2], pixels[1::2], strict=True)]
    title = wordmark()
    if height >= 11 and width >= 32 + title[0].cell_len:
        caption = Text("V O I C E   S T U D I O", style=MUTED)
        caption.align("center", title[0].cell_len)
        for row, line in enumerate(title, 2):
            whale[row].append("  ").append_text(line)
        whale[8].append("  ").append_text(caption)
        for row in whale:
            row.align("left", 32 + title[0].cell_len)
        rows = whale
    elif height >= 12 and width >= 30:
        rows = whale + [Text("Fish Audio", style=f"bold {MINT}")]
    elif height >= 5 and width >= title[0].cell_len:
        rows = title
    elif height >= 3 and width >= 23:
        rows = small_logo().split(allow_blank=True)
    else:
        return Text("Fish Audio", style=f"bold {MINT}")
    widest = max(r.cell_len for r in rows)
    for row in rows:
        row.align("center", widest)
    return Text("\n").join(rows)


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
