"""The Dockerfile installs torch in its own cached layer; its pins must match uv.lock or that layer is wasted."""
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_torch_layer_matches_the_lock() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()
    lock = tomllib.loads((ROOT / "engine/pipeline/uv.lock").read_text())
    locked = {p["name"]: p["version"] for p in lock["package"]}
    for name, arg in (("torch", "TORCH_VERSION"), ("torchaudio", "TORCHAUDIO_VERSION"), ("torchvision", "TORCHVISION_VERSION")):
        pinned = re.search(rf"^ARG {arg}=(\S+)$", dockerfile, re.M)
        assert pinned, f"{arg} default missing"
        assert pinned.group(1) == locked[name], f"Dockerfile {arg}={pinned.group(1)} but uv.lock has {name} {locked[name]}"
