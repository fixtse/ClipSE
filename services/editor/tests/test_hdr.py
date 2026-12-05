"""Camera colour: HDR (HLG/PQ) recordings, the default on recent phones, are tone-mapped to SDR once in the cut
render, a creative grade goes on top, and the editor UI previews both through the same filter chain."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vcut import color  # stdlib-only module; conftest puts engine/pipeline on sys.path

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def clip(path: Path, primaries: str, transfer: str, matrix: str) -> Path:
    tags = f"setparams=color_primaries={primaries}:color_trc={transfer}:colorspace={matrix}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=2", "-vf", tags,
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)], check=True)
    return path


def test_settings_are_clamped_and_neutral_grade_is_empty() -> None:
    c = color.normalize({"curve": "nope", "saturation": 9, "brightness": "-1", "gamma": "x", "warmth": float("nan")})
    assert c["curve"] == "hable" and c["saturation"] == 2.0 and c["brightness"] == -0.25 and c["gamma"] == 1.0
    assert c["warmth"] == 0.0
    assert color.normalize(None) == color.DEFAULTS
    assert color.grade_filter({}) == ""
    g = color.grade_filter({"saturation": 0.8, "warmth": 0.5})
    assert g.startswith("eq=saturation=0.8,lutyuv=") and g.endswith(",") and "contrast" not in g
    cinematic = color.grade_filter(color.PRESETS["cinematic"])
    assert cinematic.startswith("curves=master=") and ":blue=" in cinematic


@needs_ffmpeg
def test_hlg_and_pq_are_tone_mapped_and_sdr_is_left_alone(tmp_path: Path) -> None:
    hlg = clip(tmp_path / "hlg.mp4", "bt2020", "arib-std-b67", "bt2020nc")
    pq = clip(tmp_path / "pq.mp4", "bt2020", "smpte2084", "bt2020nc")
    sdr = clip(tmp_path / "sdr.mp4", "bt709", "bt709", "bt709")
    tone = color.tone_filter(hlg, {})
    assert "tonemap=hable" in tone and "npl=150" in tone and tone.endswith(",")
    assert "tonemap=mobius" in color.tone_filter(pq, {"curve": "mobius", "peak": 200})
    assert color.tone_filter(sdr, {}) == ""
    assert color.camera_filter(sdr, {"contrast": 1.2}) == "eq=contrast=1.2,"

    out = tmp_path / "converted.mp4"
    graded = color.camera_filter(hlg, {"saturation": 0.9, "warmth": -0.4, "gamma": 1.1})
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(hlg), "-vf", f"{graded}format=yuv420p",
                    "-c:v", "libx264", str(out)], check=True)
    assert color.tone_filter(out, {}) == "", "a converted working copy must not be tone-mapped again"


@needs_ffmpeg
def test_colour_is_per_file_and_marks_edits_using_the_file_stale(client, project) -> None:
    media = project["media"]
    cam = clip(media / "talking.mp4", "bt2020", "arib-std-b67", "bt2020nc")
    other = clip(media / "screen.mp4", "bt709", "bt709", "bt709")
    # Before any edit exists: describe and preview by path.
    info = client.get("/media/color", params={"path": str(cam)}).json()
    assert info["hdr"] is True and info["color"] == color.DEFAULTS and set(info["presets"]) == {"natural", "cinematic"}
    assert info["durationS"] == pytest.approx(2, abs=0.1)
    assert client.get("/media/color", params={"path": "/etc/passwd"}).status_code == 400

    assert client.put("/edits/demo", json={"inputs": {"talking": str(cam)}}).status_code == 200
    assert client.put("/edits/other", json={"inputs": {"talking": str(other)}}).status_code == 200
    saved = client.put("/media/color", json={"path": str(cam), "color": {"saturation": 0.8, "peak": 9999}}).json()
    assert saved["color"]["saturation"] == 0.8 and saved["color"]["peak"] == 400
    assert client.get("/edits/demo").json()["revs"]["color"] == 1
    assert client.get("/edits/other").json()["revs"].get("color", 0) == 0, "an edit not using the file stays fresh"
    client.put("/media/color", json={"path": str(cam), "color": {"saturation": 0.8, "peak": 400}})
    assert client.get("/edits/demo").json()["revs"]["color"] == 1, "an unchanged grade must not mark renders stale"
    assert client.get("/media/color", params={"path": str(other)}).json()["color"] == color.DEFAULTS

    import server.steps as steps
    assert steps.camera_color.stored(cam)["saturation"] == 0.8

    for query in ({"at": 1}, {"at": 99, "auto": "true"}, {"at": 0.5, "color": json.dumps(color.PRESETS["cinematic"])}):
        r = client.get("/media/color/preview", params={"path": str(cam), **query})
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
    assert client.get("/media/color/preview", params={"path": str(cam), "color": "{"}).status_code == 400

    # Other settings and fonts are unaffected.
    client.put("/edits/demo", json={"settings": {"layout": "full", "font": "Bebas Neue"}})
    assert client.get("/edits/demo").json()["settings"]["font"] == "Bebas Neue"
