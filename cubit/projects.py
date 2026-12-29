"""Projects on disk: a folder per project. No GTK.

    <folder>/
      project.json   name, times, the id of the conversation with Claude
      chat.jsonl     the messages, one JSON object a line
      photos/        the photos as they were given, never changed
      work/          the agent's scratch: crops, measurements, scripts
      results/       what the agent hands over; the chat shows it

A user message:       {"role": "user", "text", "photos": ["photos/a.jpg"], "ts"}
An assistant message: {"role": "assistant", "blocks": [{"t": "text"|"tool", "text"}],
                       "files": ["results/x.stl"], "error", "seconds", "ts"}
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .paths import projects_dir

PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
MODEL_TYPES = {".stl", ".3mf", ".step", ".stp", ".obj", ".sc", ".glb", ".dxf"}


def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:40] or "project"


def free_name(folder: Path, name: str) -> str:
    """`name`, or `name-2` and so on when it is taken in `folder`."""
    stem, ext = os.path.splitext(name)
    candidate, n = name, 2
    while (folder / candidate).exists():
        candidate, n = f"{stem}-{n}{ext}", n + 1
    return candidate


@dataclass
class Project:
    path: Path
    name: str
    created: float = 0
    updated: float = 0
    session: str = ""
    extra: Dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.path.name

    def save(self) -> None:
        data = {**self.extra, "name": self.name, "created": self.created, "updated": self.updated, "session": self.session}
        part = self.path / "project.json.part"
        part.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(part, self.path / "project.json")

    # --- messages
    def messages(self) -> List[Dict]:
        try:
            lines = (self.path / "chat.jsonl").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                message = json.loads(line)
            except ValueError:
                continue  # a line cut short by a crash
            if isinstance(message, dict) and message.get("role") in ("user", "assistant"):
                out.append(message)
        return out

    def append(self, message: Dict) -> None:
        with open(self.path / "chat.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.updated = time.time()
        self.save()

    # --- files
    def add_photo(self, source: Path) -> str:
        """Copies a photo in byte for byte (the EXIF carries the focal length) and returns
        its path inside the project."""
        folder = self.path / "photos"
        folder.mkdir(exist_ok=True)
        name = free_name(folder, re.sub(r"[^\w.\- ]", "_", source.name))
        shutil.copyfile(source, folder / name)
        return f"photos/{name}"

    def remove(self, relative: str) -> None:
        target = (self.path / relative).resolve()
        if self.path.resolve() in target.parents:
            target.unlink(missing_ok=True)

    def results(self) -> Dict[str, Tuple[int, int]]:
        """Every file under results/ with its time and size, to tell what a turn made."""
        out = {}
        for item in sorted((self.path / "results").rglob("*")):
            if item.is_file() and not item.is_symlink() and not item.name.startswith(".") and not item.name.endswith(".part"):
                stat = item.stat()
                out[str(item.relative_to(self.path))] = (stat.st_mtime_ns, stat.st_size)
        return out


def new_files(before: Dict, after: Dict) -> List[str]:
    """Files made or changed between two results(): pictures first, then the rest."""
    made = [name for name, stamp in after.items() if before.get(name) != stamp]
    return sorted(made, key=lambda n: (os.path.splitext(n)[1].lower() not in IMAGE_TYPES, n.lower()))


class Store:
    def __init__(self, root: Optional[Path] = None):
        self.root = root or projects_dir()

    def list(self) -> List[Project]:
        out = []
        for folder in self.root.iterdir() if self.root.is_dir() else ():
            project = self.load(folder)
            if project:
                out.append(project)
        return sorted(out, key=lambda p: p.updated, reverse=True)

    def load(self, folder: Path) -> Optional[Project]:
        try:
            data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        known = {k: data.pop(k, d) for k, d in (("name", folder.name), ("created", 0), ("updated", 0), ("session", ""))}
        return Project(folder, str(known["name"]), known["created"], known["updated"], known["session"] or "", data)

    def create(self, name: str) -> Project:
        self.root.mkdir(parents=True, exist_ok=True)
        folder = self.root / f"{slug(name)}-{uuid.uuid4().hex[:6]}"
        for sub in ("photos", "work", "results"):
            (folder / sub).mkdir(parents=True)
        project = Project(folder, name.strip(), time.time(), time.time())
        project.save()
        return project


def photo_paths(paths: Iterable[Path]) -> Tuple[List[Path], List[Path]]:
    """(photos, everything else) among dropped files; a dropped folder gives its photos."""
    photos, other = [], []
    for path in paths:
        if path.is_dir():
            photos += sorted(p for p in path.iterdir() if p.is_file() and p.suffix.lower() in PHOTO_TYPES)
        elif path.suffix.lower() in PHOTO_TYPES:
            photos.append(path)
        else:
            other.append(path)
    return photos, other
