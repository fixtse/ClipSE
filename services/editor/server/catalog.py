"""What the AI planner may use: graphic types (registered in `engine/remotion/src/motion/graphics/index.ts`),
layouts, fonts and pause labels. Served at `GET /catalog` so clients can put it in their prompts."""
from __future__ import annotations

import re

ANCHOR_HELP = (
    'Anchors point at spoken words of the cut: {"w": <src word index>} (preferred) or '
    '{"phrase": "exact words from the cut", "last": false}.'
)

GRAPHICS: list[dict] = [
    {
        "type": "callout",
        "kind": "side",
        "description": "Heading plus up to 3 short lines beside the speaker; the camera switches to the talking head "
                       "and reframes away from the text. Good for definitions and 2-3 item takeaways.",
        "fields": {
            "side": "left | right",
            "lines": "[{text, accent?: boolean, at?: anchor}] (first line is the heading, max 4 lines, max 32 chars each)",
        },
    },
    {
        "type": "stat",
        "kind": "side",
        "description": "One big animated number beside the speaker (metrics, prices, percentages).",
        "fields": {
            "side": "left | right",
            "value": "number",
            "prefix": "string? e.g. $",
            "suffix": "string? e.g. % or x",
            "decimals": "integer? default 0",
            "label": "string, max 28 chars",
            "sub": "string? max 40 chars",
        },
    },
    {
        "type": "lower-third",
        "kind": "overlay",
        "description": "Name or topic bar in the lower-left corner over the current layout. Use for introducing the "
                       "speaker, a guest, a product or a tool name.",
        "fields": {"title": "string, max 40 chars", "sub": "string? max 50 chars"},
    },
    {
        "type": "scene-headline",
        "kind": "scene",
        "description": "Full-frame headline for hooks and big claims.",
        "fields": {
            "title": "string, max 60 chars",
            "sub": "string? max 80 chars",
            "hi": "integer[]? indexes of title words to highlight",
            "pip": "none | br | tr | left | right (speaker picture-in-picture, default none)",
        },
    },
    {
        "type": "scene-quote",
        "kind": "scene",
        "description": "Full-frame quote with attribution.",
        "fields": {"text": "string, max 140 chars", "by": "string?", "pip": "none | br | tr"},
    },
    {
        "type": "scene-steps",
        "kind": "scene",
        "description": "Full-frame numbered list; each step can appear when it is said.",
        "fields": {"title": "string", "steps": "[{text, at?: anchor}] 2-6 steps, max 48 chars each", "pip": "none | br | tr"},
    },
    {
        "type": "scene-compare",
        "kind": "scene",
        "description": "Full-frame two-column comparison; the right column is the recommended/winning side.",
        "fields": {
            "title": "string?",
            "left": "{title, items: string[] (max 5)}",
            "right": "{title, items: string[] (max 5)}",
            "pip": "none | br | tr",
        },
    },
    {
        "type": "scene-code",
        "kind": "scene",
        "description": "Full-frame terminal or code window that types out. Only for commands or code actually said or "
                       "shown; never invent code.",
        "fields": {"title": "file name or shell", "lines": "string[] max 14 lines, max 90 chars", "pip": "none | br | tr (default br)"},
    },
    {
        "type": "scene-image",
        "kind": "scene",
        "description": "Full-frame screenshot or image from the project, optionally pushing in on a region.",
        "fields": {
            "image": "id of one of the provided project images",
            "label": "string? window title",
            "focus": "{x, y, w, h}? region to push in on (0-1 of the image)",
            "pip": "none | br | tr (default br)",
        },
    },
]

GRAPHIC_TYPES = {g["type"] for g in GRAPHICS}
SIDE_TYPES = {g["type"] for g in GRAPHICS if g["kind"] == "side"}

LAYOUTS = {
    "window": "Screen recording in a rounded window on a dark canvas, speaker card on the right.",
    "classic": "Screen recording edge to edge with a rounded speaker card on the right.",
    "full": "Talking head only (no screen recording).",
}

FONTS = ["inter", "plus-jakarta-sans", "space-grotesk", "outfit"]
# Besides the bundled keys above, any Google Fonts family name works ("Bebas Neue", "Montserrat"...): the renderer
# loads it from Google Fonts at render time and falls back to Inter when it cannot.
_FONT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ]{0,59}$")


def valid_font(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())
    return value if value in FONTS or _FONT_NAME.match(value) else None

PAUSE_KINDS = {
    "mid": "same sentence (thinking pause or mid-thought period): speaker's natural word gap",
    "comma": "breath inside one thought, or right before a chapter card: 0.15 s",
    "flow": "new sentence on the same topic: 0.35 s",
    "topic": "new section or idea: 0.85 s",
    "keep": "leave the pause as recorded (silent demo payoff, audio playing on camera)",
}


BROLL_STYLES = {
    "cover": "b-roll fills the frame and replaces the talking head (best over stretches with many jump cuts: "
             "it hides them; also for wide shots, product close-ups and anything that needs the whole screen)",
    "inset": "b-roll fills the frame and the talking head shrinks to a corner card (the speaker's face still "
             "matters: reactions, explanations while showing something)",
    "side": "b-roll in a large panel with the talking head beside it (comparisons, vertical or detailed footage, "
            "showing and talking at once on a steady take)",
}


def catalog() -> dict:
    return {
        "graphics": GRAPHICS,
        "layouts": LAYOUTS,
        "fonts": FONTS,
        "pauseKinds": PAUSE_KINDS,
        "anchors": ANCHOR_HELP,
        "brollStyles": BROLL_STYLES,
        "chapterStyles": {"A": "blurred freeze-frame card", "B": "typographic card on the canvas"},
    }
