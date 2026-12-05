"""HDR (HLG/PQ) recordings, the default on recent phones, are tone-mapped to SDR once in the cut render."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine/pipeline"))
# Needs the engine environment (numpy, scipy...): run with engine/pipeline/.venv/bin/python -m pytest.
tone_filter = pytest.importorskip("vcut.render").tone_filter

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def clip(path: Path, primaries: str, transfer: str, matrix: str) -> Path:
    tags = f"setparams=color_primaries={primaries}:color_trc={transfer}:colorspace={matrix}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=0.5", "-vf", tags,
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)], check=True)
    return path


def test_hlg_and_pq_are_tone_mapped_and_sdr_is_left_alone(tmp_path: Path) -> None:
    hlg = clip(tmp_path / "hlg.mp4", "bt2020", "arib-std-b67", "bt2020nc")
    pq = clip(tmp_path / "pq.mp4", "bt2020", "smpte2084", "bt2020nc")
    sdr = clip(tmp_path / "sdr.mp4", "bt709", "bt709", "bt709")
    assert "tonemap=" in tone_filter(hlg) and tone_filter(hlg).endswith(",")
    assert "tonemap=" in tone_filter(pq)
    assert tone_filter(sdr) == ""

    out = tmp_path / "converted.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(hlg), "-vf", f"{tone_filter(hlg)}format=yuv420p",
                    "-c:v", "libx264", str(out)], check=True)
    assert tone_filter(out) == "", "a converted working copy must not be tone-mapped again"
