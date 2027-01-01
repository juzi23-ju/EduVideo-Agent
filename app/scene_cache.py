"""Content-addressed, independently reusable silent video segments."""
import hashlib
import json
import os
import shutil
import uuid
from dataclasses import asdict
from pathlib import Path


def fingerprint(scene, durations, size, background=None):
    digest = hashlib.sha256(json.dumps(
        [asdict(scene), durations, size], sort_keys=True).encode())
    for module in ("presets.py", "render_html.py", "render_manim.py", "manim_scenes.py",
                   "compose.py", "storyboard.py", "cli.py"):
        digest.update(Path(__file__).with_name(module).read_bytes())
    if background:
        digest.update(background.read_bytes())
    return digest.hexdigest()


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def restore(folder, count):
    try:
        manifest = json.loads((folder / "index.json").read_text(encoding="utf-8"))
        paths = [folder / f"{i}.mp4" for i in range(count)]
        if manifest["hashes"] == [checksum(p) for p in paths]:
            return paths, manifest["frames"], manifest.get("repairs", [])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def publish(folder, segments, frames, repairs=None):
    folder.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    hashes = []
    for i, source in enumerate(segments):
        tmp = folder / f"{token}.tmp"
        shutil.copyfile(source, tmp)
        hashes.append(checksum(tmp))
        os.replace(tmp, folder / f"{i}.mp4")
    tmp = folder / f"{token}.tmp"
    tmp.write_text(json.dumps(dict(hashes=hashes, frames=frames, repairs=repairs or [])), encoding="utf-8")
    os.replace(tmp, folder / "index.json")
