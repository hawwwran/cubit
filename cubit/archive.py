"""A project as one file, to keep or to take to another computer: a zip of its folder.

What comes back in is someone else's data. Only what a project is made of is taken from it, as
plain files under the names a project has; nothing in it can land outside the new folder, and
nothing that an agent would read as its own settings comes along. No GTK."""

from __future__ import annotations

import json
import shutil
import stat
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional, Tuple

from .projects import Pin, Project, Size, Store, slug

SUFFIX = ".cubit.zip"
FILES = ("project.json", "chat.jsonl", ".scene.json")  # the last one saves comparing the photos again
FOLDERS = ("photos", "models", "results", "work")
MOST_FILES, MOST_BYTES = 20000, 8 << 30
MOST_TEXT = 64 << 20  # of project.json and the conversation, which are read whole
_AGENTS = ("claude.md", "claude.local.md", "agents.md")  # an agent takes these for instructions


class Unfit(Exception):
    """The file is not a project, or cannot be taken in."""


def file_name(project: Project) -> str:
    return f"{slug(project.name)}{SUFFIX}"


def _wanted(parts: Tuple[str, ...]) -> bool:
    """Whether a file under this name belongs to a project."""
    if not parts or any(part in ("", ".", "..") or "\\" in part or "\0" in part for part in parts):
        return False
    if len(parts) == 1:
        return parts[0] in FILES
    return parts[0] in FOLDERS and not any(part.startswith(".") or part.lower() in _AGENTS or part == "__pycache__" for part in parts)


def _files(folder: Path) -> List[Tuple[Path, Tuple[str, ...]]]:
    out = []
    for path in sorted(folder.rglob("*")):
        parts = path.relative_to(folder).parts
        if path.is_file() and not path.is_symlink() and _wanted(parts):
            out.append((path, parts))
    return out


def pack(project: Project, target: Path) -> None:
    """Writes the project into `target`. Photos and models are packed as they are: they do not get smaller."""
    part = target.with_name(target.name + ".part")
    try:
        # not strict: a photo dated before 1980, which a zip cannot say, is packed all the same
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=3, strict_timestamps=False) as packed:
            for path, parts in _files(project.path):
                stored = path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".heic", ".3mf", ".zip")
                packed.write(path, "/".join(parts), zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)


def _entries(packed: zipfile.ZipFile) -> Dict[Tuple[str, ...], zipfile.ZipInfo]:
    """The files to take, by their place in the project. A project zipped by hand has them all in one folder."""
    named = {}
    for info in packed.infolist():
        if info.is_dir() or stat.S_ISLNK(info.external_attr >> 16) or info.filename.startswith("/"):
            continue
        named[PurePosixPath(info.filename).parts] = info
    tops = {parts[0] for parts in named}
    inside = len(tops) == 1 and ("project.json",) not in named and (*tops, "project.json") in named
    found = {parts[inside:]: info for parts, info in named.items() if _wanted(parts[inside:])}
    if ("project.json",) not in found:
        raise Unfit("no project in it")
    if len(found) > MOST_FILES or sum(info.file_size for info in found.values()) > MOST_BYTES:
        raise Unfit("too large")
    if any(parts in found and found[parts].file_size > MOST_TEXT for parts in (("project.json",), ("chat.jsonl",))):
        raise Unfit("too large")
    return found


def _relative(name: object) -> bool:
    """Whether a file named so in the conversation lies in the project."""
    return isinstance(name, str) and _wanted(PurePosixPath(name).parts) and not name.startswith("/")


def _when(value: object) -> float:
    """A time the app can show, or 0."""
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1e11 else 0.


def _reads(kind, data: object) -> bool:
    """Whether the app can read this as a Pin or a Size."""
    try:
        kind.read(data)
        return True
    except (ValueError, TypeError, LookupError, AttributeError):
        return False


def _measured(kept: object) -> list:
    """The measurements whose ends are all seen in the project's own photos."""
    def inside(one: object) -> bool:
        ends = one.get("ends") if isinstance(one, dict) else None
        return isinstance(ends, list) and all(isinstance(end, dict) and isinstance(end.get("seen"), dict) and all(map(_relative, end["seen"])) for end in ends)
    return [one for one in kept if inside(one)] if isinstance(kept, list) else []


def _clean_chat(path: Path) -> None:
    """Leaves out names that point outside the project: the app would show those files, and tell the agent of them.
    And what is not of the kind the app reads, which would stop it."""
    lines = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict) or message.get("role") not in ("user", "assistant"):
            continue
        for key, missing in (("text", ""), ("photos", [])) if message["role"] == "user" else (("blocks", []), ("files", []), ("error", "")):
            message.setdefault(key, missing)
        message["ts"] = _when(message.get("ts"))
        if "seconds" in message:
            message["seconds"] = min(_when(message["seconds"]), 1e7)
        for key in ("text", "error"):
            if not isinstance(message.get(key, ""), str):
                message[key] = ""
        if "blocks" in message:
            message["blocks"] = [block for block in message["blocks"] if isinstance(block, dict) and isinstance(block.get("t"), str) and isinstance(block.get("text"), str)] if isinstance(message["blocks"], list) else []
        for key in ("photos", "files", "gone"):
            if key in message:
                message[key] = [name for name in message[key] if _relative(name)] if isinstance(message[key], list) else []
        if "pins" in message:
            message["pins"] = [pin for pin in message["pins"] if isinstance(pin, dict) and _relative(pin.get("photo")) and _reads(Pin, pin)] if isinstance(message["pins"], list) else []
        if "sizes" in message:
            message["sizes"] = [size for size in message["sizes"] if isinstance(size, dict) and isinstance(size.get("places"), list)
                                and all(isinstance(place, dict) and all(map(_relative, place)) for place in size["places"]) and _reads(Size, size)] if isinstance(message["sizes"], list) else []
        lines.append(json.dumps(message, ensure_ascii=False))
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


def unpack(source: Path, store: Store) -> Project:
    """Takes the project in `source` in as a new one. Raises Unfit when it is none."""
    fresh: Optional[Path] = None
    try:
        with zipfile.ZipFile(source) as packed:
            found = _entries(packed)
            try:
                about = json.loads(packed.read(found[("project.json",)]).decode("utf-8"))
            except ValueError as error:
                raise Unfit("no project in it") from error
            if not isinstance(about, dict):
                raise Unfit("no project in it")
            name = str(about.get("name") or "").strip()[:80] or source.name.removesuffix(SUFFIX).removesuffix(".zip")
            store.root.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(store.root).free < sum(info.file_size for info in found.values()) + (64 << 20):
                raise Unfit("not enough room on the disk")
            fresh = store.root / f".coming-{uuid.uuid4().hex[:8]}"
            for sub in ("photos", "work", "results"):
                (fresh / sub).mkdir(parents=True)
            for parts, info in found.items():
                target = fresh.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with packed.open(info) as data, open(target, "wb") as out:
                    shutil.copyfileobj(data, out)
        about.update(name=name, session="",  # the agent's memory of it stayed where it came from
                     created=_when(about.get("created")), updated=_when(about.get("updated")), waiting=about.get("waiting") is True,
                     agent=about["agent"] if isinstance(about.get("agent"), str) else "claude")
        about.pop("gone", None)  # it would be told to the agent
        if "measurements" in about:
            about["measurements"] = _measured(about["measurements"])
        (fresh / "project.json").write_text(json.dumps(about, indent=2, ensure_ascii=False), encoding="utf-8")
        if (fresh / "chat.jsonl").is_file():
            _clean_chat(fresh / "chat.jsonl")
        folder = store.root / f"{slug(name)}-{uuid.uuid4().hex[:6]}"
        fresh.rename(folder)
        fresh = None
        project = store.load(folder)
        if not project:
            shutil.rmtree(folder, ignore_errors=True)
            raise Unfit("no project in it")
        return project
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, RuntimeError, NotImplementedError, EOFError, UnicodeError) as error:
        raise Unfit(str(error)) from error
    finally:
        if fresh:
            shutil.rmtree(fresh, ignore_errors=True)
