"""Colors, fonts, and spacing for the desktop UI (dark theme).

A layered palette (base < panel < surface < raised) gives depth without
borders; one accent (aegis blue) carries interaction, with semantic
colors for status.
"""

COLORS = {
    # backgrounds, deepest to highest
    "base": "#14141f",
    "panel": "#1a1a28",
    "surface": "#222235",
    "raised": "#2b2b42",
    "overlay": "#3a3a556",
    "border": "#2e2e46",
    # text
    "text": "#e6e8f2",
    "muted": "#a0a4c0",
    "faint": "#6b6f8c",
    # brand + interaction
    "aegis": "#8ab4ff",
    "aegis_dim": "#5b7fd0",
    "accent": "#c4a7f0",
    # speakers
    "user": "#8ce0a8",
    "tool": "#f2d08a",
    # semantic
    "ok": "#8ce0a8",
    "warn": "#f0a0b4",
    "info": "#8ab4ff",
    "idle": "#f2d08a",
    "sleep": "#a0a4c0",
    # code
    "code_bg": "#0e0e17",
    "code_fg": "#f0dcd4",
    # track for bars
    "track": "#2e2e46",
}

# Fix the accidental typo above (kept explicit, not computed).
COLORS["overlay"] = "#3a3a55"

FONT_FAMILY = "Segoe UI"
FONT_SEMI = "Segoe UI Semibold"
FONT_MONO_FAMILY = "Cascadia Mono"

FONT_MAIN = (FONT_FAMILY, 11)
FONT_BOLD = (FONT_SEMI, 11)
FONT_LABEL = (FONT_FAMILY, 9)
FONT_SMALL = (FONT_FAMILY, 8)
FONT_HEADER = (FONT_SEMI, 13)
FONT_WORDMARK = (FONT_SEMI, 15)
FONT_SECTION = (FONT_SEMI, 9)
FONT_CARD_TITLE = (FONT_SEMI, 10)
FONT_CARD_BODY = (FONT_FAMILY, 10)
FONT_MONO = (FONT_MONO_FAMILY, 10)
FONT_MONO_SMALL = (FONT_MONO_FAMILY, 9)

PAD = 14
GAP = 8


def confidence_color(value):
    """Green when strong, amber mid, red when weak."""
    if value >= 80:
        return COLORS["ok"]
    if value >= 50:
        return COLORS["tool"]
    return COLORS["warn"]


RHYTHM_COLORS = {
    "awake": COLORS["ok"],
    "idle": COLORS["idle"],
    "sleeping": COLORS["sleep"],
}
