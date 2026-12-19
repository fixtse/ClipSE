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
        "description": "Name or topic bar in the lower-left corner over the current layout. Use for a guest, a "
                       "product or a tool name (the creator's own intro is name-tag).",
        "fields": {"title": "string, max 40 chars", "sub": "string? max 50 chars"},
    },
    {
        "type": "name-tag",
        "kind": "overlay",
        "description": "The creator introducing themself (\"Hi, I'm <name>\"): channel logo badge with \"HI, I'M\" over "
                       "the name. Use once, from the word the name is said until ~4 s later. Not for guests or "
                       "products (use lower-third).",
        "fields": {"name": "string? default: the channel name", "greeting": "string? default \"Hi, I'm\""},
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
    {
        "type": "scene-voice",
        "kind": "scene",
        "description": "Voice commands driving a device's screen: each spoken command pops up in a speech bubble at the "
                       "moment it is said and the screen it opens (a project image) rises under it. Use when the "
                       "speaker lists things you can say to a device and what it shows; once, over the whole list.",
        "fields": {
            "title": "string, max 40 chars, e.g. 'Just ask the panel'",
            "sub": "string? max 90 chars",
            "steps": "[{say, image, caption?, at}] 2-4 steps: say = the command as spoken (max 40 chars), image = id "
                     "of the project image of the screen it opens, caption = max 28 chars, at = anchor of the command",
            "pip": "none | br | tr (default none)",
        },
    },
    {
        "type": "product",
        "kind": "side",
        "description": "A device, product or brand beside the speaker: its photo or logo from the provided project "
                       "images, with the name under it. Use when the speaker names something that has a project image, "
                       "from that word for 3-6 s.",
        "fields": {
            "side": "left | right",
            "image": "id of one of the provided project images",
            "name": "string, max 40 chars, e.g. 'Sonoff ZBDongle-E'",
            "sub": "string? max 50 chars, e.g. what it is or its price as said",
            "logo": "bool? the image is a logo (shown smaller); detected from the image when omitted",
        },
    },
    {
        "type": "member-credits",
        "kind": "side",
        "description": "Thank-you credits: the channel's active members' names scroll up beside the speaker while they "
                       "thank their members or supporters (\"all these amazing people\"). The names are filled in "
                       "automatically; never list them. Use once, 8-15 s long.",
        "fields": {"side": "left | right", "title": "string? max 40 chars, default 'Thank you, members!'",
                   "hideNames": "[string]? member names to leave out, only when the creator asks"},
    },
    {
        "type": "popup-list",
        "kind": "side",
        "description": "Pop-up card listing things as the speaker names them: each item pops in at its own word with a "
                       "round check / question / cross / number badge. Use whenever 2-6 things are enumerated (features, "
                       "reasons, steps, doubts), even short ones.",
        "fields": {
            "side": "left | right",
            "title": "string? max 40 chars, e.g. 'For me'",
            "items": "[{text, at: anchor}] 2-6 items, max 40 chars each; anchor each at the word where it is said",
            "icon": "check | question | cross | number | dot (default check)",
            "tone": "positive (green) | concern (orange) | negative (red) | accent | neutral",
        },
    },
    {
        "type": "scene-board",
        "kind": "scene",
        "description": "Full-frame board on a light background with one or two cards of items that pop in as they are "
                       "said, and (with two columns) a score card on top counting each side. For pros vs cons, for vs "
                       "against, what works vs what worries.",
        "fields": {
            "columns": "[{title, label?: short counter label e.g. 'FOR' / 'WORRIES', tone, icon, items: [{text, at: anchor}] max 5}] 1-2 columns",
            "tally": "boolean? show the counting score card (default true with two columns)",
        },
    },
    {
        "type": "tally",
        "kind": "overlay",
        "description": "Small running score card at the top of the frame for something that recurs through the video "
                       "(reasons for vs against, problems found, times something failed). Add one each time a count "
                       "changes, 3-5 s long, with the previous value in `from` so the number rolls up and pulses.",
        "fields": {"counters": "[{label: max 14 chars, value: integer, from?: integer previous value, tone}] 1-3 counters"},
    },
    {
        "type": "question",
        "kind": "overlay",
        "description": "When the speaker asks the viewers a question: a pinned-comment card with the channel's logo and "
                       "name, the question typing in, and optional answer buttons. 4-7 s.",
        "fields": {
            "text": "string, the question, max 90 chars",
            "answers": "string[]? 2-3 short answers, e.g. ['Yes', 'No'] for yes/no questions",
            "pinned": "string? pinned label, e.g. 'Pinned by'",
        },
    },
    {
        "type": "subscribe",
        "kind": "overlay",
        "description": "Subscribe call to action when the speaker asks to subscribe (or like / follow): channel logo and "
                       "name, a cursor clicks the subscribe button and the bell rings, with click and bell sounds. 3-5 s, "
                       "starting at the word 'subscribe'.",
        "fields": {"label": "string? button text, e.g. 'Subscribe'", "done": "string? text after the click, e.g. 'Subscribed'"},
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
    "phone": "portrait b-roll (phone footage or a recording of a phone's screen) inside a phone frame with the "
             "talking head in a large card beside it (apps, phone demos, any vertical clip)",
}


def catalog() -> dict:
    return {
        "graphics": GRAPHICS,
        "layouts": LAYOUTS,
        "fonts": FONTS,
        "pauseKinds": PAUSE_KINDS,
        "anchors": ANCHOR_HELP,
        "brollStyles": BROLL_STYLES,
        "chapterStyles": {"C": "small title in the top-left corner over the running video (default; nothing inserted)",
                          "A": "blurred freeze-frame card inserted between chapters",
                          "B": "typographic card on the canvas inserted between chapters"},
    }
