"""Projects on disk: a folder per project. No GTK.

    <folder>/
      project.json   name, times, the agent and the id of its conversation
      chat.jsonl     the messages, one JSON object a line
      photos/        the photos as they were given, never changed
      models/        the user's own models, and a 3MF to show beside each of another kind
      work/          the agent's scratch: crops, measurements, scripts
      results/       what the agent hands over; the chat shows it

A user message:       {"role": "user", "text", "photos": ["photos/a.jpg"], "ts"}, and with marked places
                       "pins": [{"photo", "x", "y", "model"}], x and y in parts of the photo
An assistant message: {"role": "assistant", "blocks": [{"t": "text"|"tool", "text"}],
                       "files": ["results/x.stl"], "error", "seconds", "ts"}
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple, Union

from .paths import projects_dir

PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}
_LIST_ITEM = re.compile(r"\s*([-*•]|\d+[.)])\s")
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
ADDED_TYPES = {".step", ".stp", ".stl", ".3mf", ".obj"}  # models the user can add
MODEL_TYPES = {".stl", ".3mf", ".step", ".stp", ".obj", ".sc", ".glb", ".dxf"}
CONVERTED = (".step", ".stp", ".sc", ".stl", ".obj", ".glb")  # models that a 3MF can be made of to look at, the exact ones first


def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:40] or "project"


def free_name(folder: Path, name: str, *others: Path) -> str:
    """`name`, or `name-2` and so on when it is taken in `folder` or the others."""
    stem, ext = os.path.splitext(name)
    candidate, n = name, 2
    while any((where / candidate).exists() for where in (folder, *others)):
        candidate, n = f"{stem}-{n}{ext}", n + 1
    return candidate


class Pin(NamedTuple):
    """A place the user marked in a photo. Its number is its place in the list."""
    photo: str
    x: float
    y: float
    model: str = ""  # that was shown over the photo

    @classmethod
    def read(cls, data: Dict) -> Pin:
        return cls(str(data["photo"]), float(data["x"]), float(data["y"]), str(data.get("model") or ""))


def pins_of(message: Dict) -> List[Pin]:
    return [Pin.read(data) for data in message.get("pins") or ()]


class Size(NamedTuple):
    """Something the user measured on the photos, as it is told to the agent."""
    number: int  # in the list beside the photos
    kind: str
    text: str
    places: Tuple[Dict[str, Tuple[float, float]], ...]  # of its ends: pixels of each photo
    name: str = ""  # what the user calls it

    @classmethod
    def read(cls, data: Dict) -> Size:
        return cls(int(data["number"]), str(data["kind"]), str(data["text"]),
                   tuple({str(photo): (float(x), float(y)) for photo, (x, y) in place.items()} for place in data["places"]), str(data.get("name") or ""))


def sizes_of(message: Dict) -> List[Size]:
    return [Size.read(data) for data in message.get("sizes") or ()]


class ModelSet(NamedTuple):
    """One model in all the formats it was made in."""
    name: str
    shown: str  # the 3MF among them, which the app can show; "" when there is none
    files: Tuple[str, ...]
    own: bool  # the user's, not a result of the agent

    @property
    def viewed(self) -> str:
        """The file to look at in 3D: the 3MF, or else one a 3MF can be made of; "" when there is none."""
        return self.shown or next((name for kind in CONVERTED for name in self.files if name.lower().endswith(kind)), "")


@dataclass
class Project:
    path: Path
    name: str
    created: float = 0
    updated: float = 0
    session: str = ""
    agent: str = "claude"   # whose session that is
    waiting: bool = False   # the last answer ends with a question
    extra: Dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.path.name

    def save(self) -> None:
        data = {**self.extra, "name": self.name, "created": self.created, "updated": self.updated, "session": self.session,
                "agent": self.agent, "waiting": self.waiting}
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
        return f"photos/{self._copy(source, 'photos').name}"

    def add_model(self, source: Path) -> Path:
        """Copies in a model of the user's. No result has its name: where a model stands is kept by the name."""
        return self._copy(source, "models", self.path / "results")

    def remove_model(self, model: ModelSet) -> None:
        """In all its formats, with all that is known about its place."""
        for name in model.files:
            self.remove(name)
            shutil.rmtree(self.preview_folder(name), ignore_errors=True)
        if not model.shown:
            return
        shown = Path(model.shown).name
        (self.path / "work" / f"{shown}.placed.json").unlink(missing_ok=True)
        kept, seen = self.extra.get("stands"), self.shown()
        if isinstance(kept, dict) and kept.pop(shown, None) is not None or model.shown in seen:
            self.extra["shown"] = [name for name in seen if name != model.shown]
            self.save()

    def remove_photo(self, relative: str) -> None:
        """With what was measured in it and what was kept for it alone. A photo the agent was given is
        named in `gone`, for the next message to tell that it is no more."""
        told = relative in self._told("photos")
        self.remove(relative)
        self.extra["measurements"] = [one for one in self.measurements() if relative not in measured_in(one)]
        self.extra["zeros"] = {photo: cube for photo, cube in self.zeros().items() if photo != relative}
        stands = self.extra.get("stands")
        for of_model in stands.values() if isinstance(stands, dict) else ():
            if isinstance(of_model, dict):
                of_model.pop(relative, None)
        if told:
            self.extra["gone"] = [*self.gone(), relative]
        self.save()

    def gone(self) -> List[str]:
        """Photos that were deleted since the agent was last written to."""
        kept = self.extra.get("gone")
        return [name for name in kept if isinstance(name, str)] if isinstance(kept, list) else []

    def take_gone(self) -> List[str]:
        gone = self.gone()
        if self.extra.pop("gone", None) is not None:
            self.save()
        return gone

    def _copy(self, source: Path, into: str, *others: Path) -> Path:
        folder = self.path / into
        folder.mkdir(exist_ok=True)
        copy = folder / free_name(folder, re.sub(r"[^\w.\- ]", "_", source.name), *others)
        shutil.copyfile(source, copy)
        return copy

    def _told(self, key: str) -> List[str]:
        """Files the messages speak of that are still there, each once, in the order of the chat."""
        names = dict.fromkeys(name for message in self.messages() for name in message.get(key) or ())
        return [name for name in names if (self.path / name).is_file()]

    def photos(self) -> List[str]:
        """The photos in the order they were sent, then those that were not."""
        sent = self._told("photos")
        folder = self.path / "photos"
        there = sorted(p.name for p in folder.iterdir() if p.suffix.lower() in PHOTO_TYPES) if folder.is_dir() else []
        return sent + [f"photos/{name}" for name in there if f"photos/{name}" not in sent]

    def pictures(self) -> List[str]:
        """The pictures among the results."""
        return [name for name in self._told("files") if Path(name).suffix.lower() in IMAGE_TYPES]

    def models(self) -> List[str]:
        """Those that can be shown over the photos. First the ones known to stand in them, of each kind the newest."""
        def rank(name: str) -> Tuple[bool, float]:
            return (self.path / "work" / f"{Path(name).name}.placed.json").is_file(), made[name][0]
        made = {name: about for name, about in {**self.results(), **self._files("models")}.items() if Path(name).suffix.lower() == ".3mf"}
        return sorted(made, key=rank, reverse=True)

    def model_sets(self) -> List[ModelSet]:
        """Every model once, with all its formats: first those that can be shown, in the order of `models`, then the rest by name."""
        sets: Dict[Tuple[str, str], List[str]] = {}
        for name in (*self.results(), *self._files("models")):
            path = Path(name)
            if path.suffix.lower() not in MODEL_TYPES:
                continue
            own = path.parts[0] == "models"
            # One of the user's that is of another kind has a 3MF beside it, named after the whole of its name.
            beside = own and path.suffix.lower() == ".3mf" and Path(path.stem).suffix.lower() in ADDED_TYPES
            whole = path.name if own and not beside else path.stem
            sets.setdefault((str(path.parent), whole), []).append(name)
        order = self.models()
        out = []
        for (folder, whole), files in sets.items():
            shown = next((name for name in files if name in order), "")
            files.sort(key=lambda name: (name != shown, name.lower()))
            out.append(ModelSet(Path(whole).stem if folder.startswith("models") else whole, shown, tuple(files), folder.startswith("models")))
        return sorted(out, key=lambda one: (order.index(one.shown), "") if one.shown else (len(order), one.name.lower()))

    def stands(self, model: str) -> Dict[str, Union[Dict, List[float]]]:
        """Where the user put a model: what placing.Anchor writes, for all the photos under "" and for one
        under its name. Before there were anchors, each photo had what placing.Stand holds, in a list."""
        kept = self.extra.get("stands")
        kept = kept.get(model) if isinstance(kept, dict) else None
        return dict(kept) if isinstance(kept, dict) else {}

    def keep_stands(self, model: str, stands: Dict[str, Union[Dict, List[float]]]) -> None:
        kept = self.extra.get("stands")
        self.extra["stands"] = {**(kept if isinstance(kept, dict) else {}), model: stands}
        self.save()

    def shown(self) -> List[str]:
        """The models the user last saw over the photos."""
        kept = self.extra.get("shown")
        return [name for name in kept if isinstance(name, str)] if isinstance(kept, list) else []

    def keep_shown(self, models: List[str]) -> None:
        if models != self.shown():
            self.extra["shown"] = models
            self.save()

    def has_stand(self, photo: str) -> bool:
        """From the time before anchors."""
        kept = self.extra.get("stands")
        return isinstance(kept, dict) and any(isinstance(of_model, dict) and isinstance(of_model.get(photo), list) for of_model in kept.values())

    def zero(self, photo: str) -> str:
        """The cube whose bottom is height 0 in a photo, when the user chose one."""
        return str(self.zeros().get(photo) or "")

    def zeros(self) -> Dict[str, str]:
        kept = self.extra.get("zeros")
        return dict(kept) if isinstance(kept, dict) else {}

    def keep_zeros(self, zeros: Dict[str, str]) -> None:
        self.extra["zeros"] = zeros
        self.save()

    def keep_zero(self, photo: str, cube: str) -> None:
        self.keep_zeros({**self.zeros(), photo: cube})

    def measurements(self) -> List[Dict]:
        """What measuring.Taken writes."""
        kept = self.extra.get("measurements")
        return [one for one in kept if isinstance(one, dict)] if isinstance(kept, list) else []

    def keep_measurements(self, measurements: List[Dict]) -> None:
        if measurements != self.measurements():
            self.extra["measurements"] = measurements
            self.save()

    def photos_level(self) -> str:
        """What the photos are good for together, as quality.advice graded them: "" while that is not known of these photos."""
        kept = self.extra.get("set")
        known = isinstance(kept, dict) and kept.get("photos") == self.photos() and kept.get("level") in ("good", "fair", "bad")
        return kept["level"] if known else ""

    def keep_photos_level(self, level: str) -> None:
        kept = {"photos": self.photos(), "level": level}
        if self.extra.get("set") != kept:
            self.extra["set"] = kept
            self.save()

    def preview_folder(self, relative: str) -> Path:
        """Where the 3MF made of a model of another kind, to look at, is kept. Hidden: it is not a result, and is made again when needed."""
        return self.path / ".previews" / hashlib.sha256(relative.encode()).hexdigest()[:16]

    def remove(self, relative: str) -> None:
        target = (self.path / relative).resolve()
        if self.path.resolve() in target.parents:
            target.unlink(missing_ok=True)

    def results(self) -> Dict[str, Tuple[int, int]]:
        """Every file under results/ with its time and size, to tell what a turn made."""
        return self._files("results")

    def _files(self, folder: str) -> Dict[str, Tuple[int, int]]:
        out = {}
        for item in sorted((self.path / folder).rglob("*")):
            if item.is_file() and not item.is_symlink() and not item.name.startswith(".") and not item.name.endswith((".part", ".bak")):
                stat = item.stat()
                out[str(item.relative_to(self.path))] = (stat.st_mtime_ns, stat.st_size)
        return out


def measured_in(measurement: Dict) -> List[str]:
    """The photos a measurement, as measuring.Taken writes it, has its ends in."""
    ends = measurement.get("ends")
    return [photo for end in ends if isinstance(end, dict) and isinstance(end.get("seen"), dict) for photo in end["seen"]] if isinstance(ends, list) else []


def split_question(message: Dict) -> Tuple[str, str]:
    """(the last text without its question, the question). An answer asks when its last paragraph
    ends with a question mark; a list of possible answers under it belongs to the question."""
    text = next((b["text"] for b in reversed(message.get("blocks") or ()) if b["t"] == "text"), "").strip()
    lines = text.split("\n")
    end = len(lines)
    while end and (not lines[end - 1].strip() or _LIST_ITEM.match(lines[end - 1])):
        end -= 1
    rest, _, last = "\n".join(lines[:end]).strip().rpartition("\n\n")
    asks = any(part.rstrip(' *_")”“').endswith("?") for part in (last, text))
    if not asks or message.get("error") or message.get("stopped"):
        return text, ""
    return rest.strip(), text[len(rest):].strip()


def split_answers(question: str) -> Tuple[str, List[str]]:
    """(the question, the answers it offers), for a question that ends with a list of them. A list
    of further questions is not one to choose from."""
    lines = question.split("\n")
    first = next((i for i, line in enumerate(lines) if _LIST_ITEM.match(line)), len(lines))
    answers = [_LIST_ITEM.sub("", line, count=1).replace("**", "").replace("`", "").strip() for line in lines[first:] if line.strip()]
    clean = all(_LIST_ITEM.match(line) and line == line.lstrip() for line in lines[first:] if line.strip())
    if not first or not clean or not 2 <= len(answers) <= 6 or any(not a or a.endswith("?") for a in answers):
        return question, []
    return "\n".join(lines[:first]).strip(), answers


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
            if folder.name.startswith("."):
                continue  # one that is still coming in, see archive.py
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
        known = {k: data.pop(k, d) for k, d in (("name", folder.name), ("created", 0), ("updated", 0), ("session", ""), ("agent", "claude"), ("waiting", False))}
        return Project(folder, str(known["name"]), known["created"], known["updated"], known["session"] or "",
                       str(known["agent"]), bool(known["waiting"]), data)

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
