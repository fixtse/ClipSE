from fractions import Fraction
from xml.etree import ElementTree as ET

from server.resolve_export import write_timeline


def test_resolve_timeline_uses_frame_accurate_tracks_and_relative_media(tmp_path):
    destination = tmp_path / "Timeline.fcpxml"
    write_timeline(destination, "Edit & review", Fraction(30000, 1001), 25, 1920, 1080)
    xml = ET.parse(destination)
    assert xml.find("resources/format").get("frameDuration") == "1001/30000s"
    assert xml.find(".//project").get("name") == "Edit & review"
    assert xml.find(".//sequence").get("duration") == "1001/1200s"
    picture = xml.find(".//spine/asset-clip")
    assert picture.attrib["ref"] == "r2"
    assert [(clip.get("lane"), clip.get("audioRole")) for clip in picture] == [
        ("1", None), ("-1", "dialogue"), ("-2", "music"), ("-3", "effects"),
    ]
    assert [node.attrib["src"] for node in xml.findall(".//media-rep")] == [
        "./Media/picture.mov", "./Media/graphics.mov", "./Media/dialogue.wav",
        "./Media/music.wav", "./Media/effects.wav",
    ]
