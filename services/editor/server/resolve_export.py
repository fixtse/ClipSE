"""Write a Resolve-compatible FCPXML timeline for the rendered media layers."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from .workspace import atomic_write

LAYERS = (
    ("picture", "Picture", "mov", None),
    ("graphics", "Graphics and chapter cards", "mov", None),
    ("dialogue", "Dialogue", "wav", "dialogue"),
    ("music", "Music", "wav", "music"),
    ("effects", "Sound effects", "wav", "effects"),
)


def seconds(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}s" if value.denominator != 1 else f"{value.numerator}s"


def write_timeline(destination: Path, title: str, fps: Fraction, frames: int,
                   width: int, height: int) -> None:
    duration = seconds(Fraction(frames) / fps)
    root = ET.Element("fcpxml", version="1.9")
    resources = ET.SubElement(root, "resources")
    ET.SubElement(resources, "format", id="r1", frameDuration=seconds(1 / fps),
                  width=str(width), height=str(height))
    files = []
    for index, (key, name, extension, role) in enumerate(LAYERS, start=2):
        identifier = f"r{index}"
        filename = f"{key}.{extension}"
        attributes = ({"hasAudio": "1", "audioSources": "1", "audioChannels": "2", "audioRate": "48000"}
                      if role else {"hasVideo": "1", "format": "r1"})
        asset = ET.SubElement(resources, "asset", id=identifier, name=name, start="0s",
                              duration=duration, **attributes)
        ET.SubElement(asset, "media-rep", kind="original-media", src=f"./Media/{filename}")
        files.append((identifier, name, role))

    library = ET.SubElement(root, "library")
    event = ET.SubElement(library, "event", name=title)
    project = ET.SubElement(event, "project", name=title)
    sequence = ET.SubElement(project, "sequence", format="r1", duration=duration, tcStart="0s",
                             audioLayout="stereo", audioRate="48k")
    spine = ET.SubElement(sequence, "spine")
    picture = ET.SubElement(spine, "asset-clip", ref=files[0][0], name=files[0][1], format="r1",
                            offset="0s", start="0s", duration=duration)
    for lane, (identifier, name, role) in zip((1, -1, -2, -3), files[1:]):
        attributes = {"audioRole": role} if role else {"format": "r1"}
        ET.SubElement(picture, "asset-clip", ref=identifier, name=name, lane=str(lane),
                      offset="0s", start="0s", duration=duration, **attributes)
    ET.indent(root)
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + ET.tostring(root, encoding="unicode")
    atomic_write(destination, xml)
