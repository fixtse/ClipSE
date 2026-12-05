"""Post-render housekeeping: export finished files next to the original recordings (`export/`), and optionally
clean up large regenerable working media (`vcut clean --yes`) once the user confirms the export."""
from __future__ import annotations

import glob
import os
import shutil
import tempfile
from pathlib import Path

from .common import Project, ensure_writable, ffprobe, load_json, save_json

MEDIA = {".mp4", ".mov", ".m4a", ".wav", ".npy"}


def _final(project: Project) -> Path:
    return project.out / f"{project.name}_final_4k.mp4"


def _duration(path: Path) -> float:
    return float(ffprobe(path)["format"]["duration"])


def export(project: Project, src: Path | None = None, dest_dir: Path | None = None) -> list[Path]:
    src = Path(src) if src else _final(project)
    if not src.exists():
        raise SystemExit(f"Nothing to export: {src} does not exist (render + master the final first).")
    originals = {p.resolve() for p in project.originals()}
    dest_dir = Path(dest_dir) if dest_dir else project.talking.resolve().parent / "export"
    if dest_dir.name != "export":
        raise SystemExit(f"Export folder must be named 'export' (got {dest_dir}).")
    dest_dir.mkdir(exist_ok=True)
    files = [src] + [project.out / n for n in ("youtube_chapters.txt", "description.md") if (project.out / n).exists()]
    done = []
    for f in files:
        dst = dest_dir / f.name
        k = 2
        while dst.exists():
            dst = dest_dir / f"{f.stem}_{k}{f.suffix}"
            k += 1
        if dst.resolve() in originals:
            raise SystemExit(f"Refusing to write onto an original recording: {dst}")
        part = dst.with_name(dst.name + ".part")
        shutil.copyfile(f, part)
        if part.stat().st_size != f.stat().st_size:
            part.unlink()
            raise SystemExit(f"Copy size mismatch for {f.name}; nothing exported.")
        part.rename(dst)
        if f.suffix == ".mp4" and abs(_duration(dst) - _duration(f)) > 0.05:
            raise SystemExit(f"Exported {dst} does not play back at the same length as {f}.")
        print(f"[export] {f.name} -> {dst} ({f.stat().st_size / 1e9:.2f} GB)")
        done.append(dst)
    rec = project.out / "export.json"
    if src.suffix.lower() in (".mp4", ".mov") or not rec.exists():
        save_json(rec, {"video": str(done[0]), "size": src.stat().st_size, "files": [str(d) for d in done]})
    else:
        # Exporting metadata/descriptions later must not overwrite the verified video entry checked by `vcut clean`
        old = load_json(rec)
        save_json(rec, {**old, "files": old.get("files", []) + [str(d) for d in done]})
    return done


def _frames_dir(project: Project, p: Path) -> Path | None:
    """Raw `*_frames` directories or hybrid Remotion frame caches (`out/hybrid*/frames`)."""
    for parent in p.relative_to(project.dir).parents:
        if parent.name.endswith("_frames") or (parent.name == "frames" and parent.parent.name.startswith("hybrid")):
            return project.dir / parent
    return None


def _cleanable(project: Project) -> list[Path]:
    originals = {p.resolve() for p in project.originals()}
    found = []
    for root, dirs, names in os.walk(project.dir):
        dirs[:] = [d for d in dirs if d != "inputs"]
        for n in names:
            p = Path(root) / n
            if p.is_symlink() or p.resolve() in originals:
                continue
            if p.suffix.lower() not in MEDIA and _frames_dir(project, p) is None:
                continue
            ensure_writable(p)
            found.append(p)
    return sorted(found, key=lambda p: -p.stat().st_size)


def clean(project: Project, yes: bool = False, skip_export_check: bool = False) -> int:
    if not skip_export_check:
        rec = project.out / "export.json"
        if not rec.exists():
            raise SystemExit("No export.json: run `vcut export` first (or pass --skip-export-check).")
        e = load_json(rec)
        v = Path(e["video"])
        if not v.exists() or v.stat().st_size != e["size"]:
            raise SystemExit(f"Exported final is missing or changed size on disk: {v}. Not cleaning.")
        print(f"[clean] export verified: {v}")
    files = _cleanable(project)
    temps = [Path(d) for d in glob.glob(os.path.join(tempfile.gettempdir(), "react-motion-render*"))]
    total = sum(p.stat().st_size for p in files)
    frame_dirs: dict[Path, list[Path]] = {}
    for p in files:
        d = _frames_dir(project, p)
        if d is not None:
            frame_dirs.setdefault(d, []).append(p)
        else:
            print(f"  {p.stat().st_size / 1e6:9.0f} MB  {p.relative_to(project.dir)}")
    for d, fs in sorted(frame_dirs.items()):
        print(f"  {sum(f.stat().st_size for f in fs) / 1e6:9.0f} MB  {d.relative_to(project.dir)}/ ({len(fs)} frames)")
    if temps:
        print(f"  + {len(temps)} leftover Remotion temp folder(s)")
    status = "deleted" if yes else "would be deleted (dry run). Ask the user to verify the exported file before passing --yes"
    print(f"[clean] {len(files)} files, {total / 1e9:.1f} GB {status}")
    if yes:
        for p in files:
            p.unlink()
        for d in temps:
            shutil.rmtree(d, ignore_errors=True)
        proxy = project.out / "proxy"
        if proxy.exists() and not any(proxy.iterdir()):
            proxy.rmdir()
        for d in sorted(frame_dirs, key=lambda d: -len(d.parts)):
            for sub in sorted(d.rglob("*"), key=lambda s: -len(s.parts)):
                if sub.is_dir() and not any(sub.iterdir()):
                    sub.rmdir()
            if d.exists() and not any(d.iterdir()):
                d.rmdir()
    return total
