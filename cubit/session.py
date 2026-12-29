"""One project's conversation: its messages and the Claude Code run that is answering.

It lives apart from the window, so work goes on in one project while another is shown."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

from gi.repository import Gio, GLib, GObject

from . import agent
from .host import host_cmd
from .paths import toolbox_dir, venv_python
from .projects import IMAGE_TYPES, Project, new_files

log = logging.getLogger("cubit")


def run_lines(argv: List[str], on_line: Callable[[str], None], on_end: Callable[[bool, str], None],
              stdin: Optional[str] = None) -> Optional[Gio.Subprocess]:
    """Runs a command, giving its output line by line. on_end(ok, stderr) comes once, last."""
    flags = Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE
    if stdin is not None:
        flags |= Gio.SubprocessFlags.STDIN_PIPE
    try:
        process = Gio.Subprocess.new(argv, flags)
    except GLib.Error as error:
        GLib.idle_add(on_end, False, error.message)
        return None
    if stdin is not None:
        pipe = process.get_stdin_pipe()
        pipe.write_all_async(stdin.encode(), GLib.PRIORITY_DEFAULT, None,
                             lambda p, r: _finish_write(p, r))
    errors: List[str] = []
    out = Gio.DataInputStream.new(process.get_stdout_pipe())
    err = Gio.DataInputStream.new(process.get_stderr_pipe())
    waiting = {"out", "err", "exit"}

    def ended(part):
        waiting.discard(part)
        if not waiting:
            on_end(process.get_if_exited() and process.get_exit_status() == 0, "\n".join(errors[-40:]))

    def pump(stream, take, part):
        def ready(source, result):
            # The utf8 variant: the plain one gives b"" for an empty line and for the end alike.
            try:
                line, _ = source.read_line_finish_utf8(result)
            except GLib.Error as error:
                line = "" if error.domain == "g_convert_error" else None
            if line is None:
                ended(part)
                return
            try:
                take(line)
            except Exception:  # a line that cannot be shown must not end the run
                log.exception("output line")
            source.read_line_async(GLib.PRIORITY_DEFAULT, None, ready)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, ready)

    pump(out, on_line, "out")
    pump(err, errors.append, "err")

    def exited(p, result):
        try:
            p.wait_finish(result)
        except GLib.Error:
            pass
        ended("exit")
    process.wait_async(None, exited)
    return process


def _finish_write(pipe, result):
    try:
        pipe.write_all_finish(result)
    except GLib.Error:
        pass  # it ended without reading; its own message says why
    pipe.close_async(GLib.PRIORITY_DEFAULT, None, None)


class Session(GObject.Object):
    __gsignals__ = {
        "message": (GObject.SignalFlags.RUN_FIRST, None, (object,)),  # a new message was added
        "progress": (GObject.SignalFlags.RUN_FIRST, None, ()),        # the answer grew
        "state": (GObject.SignalFlags.RUN_FIRST, None, ()),           # running or not
    }

    def __init__(self, project: Project, settings: Dict, claude: Callable[[], str]):
        super().__init__()
        self.project = project
        self.settings = settings
        self.claude = claude
        self.messages = project.messages()
        self.answer: Optional[Dict] = None   # the message being written
        self.activity = ""
        self.started = 0.0
        self._process: Optional[Gio.Subprocess] = None
        self._stopping = False
        self._retried = False

    @property
    def running(self) -> bool:
        return self.answer is not None

    def send(self, text: str, photos: List[str]) -> None:
        message = {"role": "user", "text": text, "photos": photos, "ts": time.time()}
        self.messages.append(message)
        self.project.append(message)
        self.emit("message", message)
        self.answer = {"role": "assistant", "blocks": [], "files": [], "error": "", "seconds": 0, "ts": time.time()}
        self.messages.append(self.answer)
        self.activity, self.started = "Getting started", time.time()
        self._stopping = self._retried = False
        self._before = self.project.results()
        self._turn = (text, photos)
        self.emit("message", self.answer)
        self.emit("state")
        self._run(agent.prompt(text, photos))

    def stop(self) -> None:
        if not self.running or self._stopping:
            return
        self._stopping = True
        self.activity = "Stopping"
        self.emit("progress")
        if self._process:
            process = self._process
            process.send_signal(15)
            GLib.timeout_add_seconds(5, lambda: (process.force_exit() if self._process is process else None) and False)

    def _run(self, prompt: str) -> None:
        cwd = str(self.project.path)
        argv = agent.argv(self.claude() or "claude", toolbox_dir(), venv_python(), self.settings["model"], self.project.session)
        self._parser, self._error = agent.Parser(cwd), ""
        self._process = run_lines(host_cmd(argv, agent.environment(self.settings["claude_config"]), cwd),
                                  self._line, self._ended, prompt)

    def _line(self, line: str) -> None:
        for event in self._parser.feed(line):
            kind, blocks = event[0], self.answer["blocks"]
            if kind == "session":
                self.project.session = event[1]
            elif kind == "text_start":
                blocks.append({"t": "text", "text": ""})
            elif kind == "text":
                if not blocks or blocks[-1]["t"] != "text":
                    blocks.append({"t": "text", "text": ""})
                blocks[-1]["text"] += event[1]
                self.activity = "Writing"
            elif kind == "tool":
                self.activity = event[1]
                blocks.append({"t": "tool", "text": event[2]})
            elif kind == "error":
                self._error = event[1]
        self.emit("progress")

    def _ended(self, ok: bool, stderr: str) -> None:
        self._process = None
        if not self.project.path.is_dir():
            self._finish()
            return
        error = self._error or ("" if ok else stderr.strip() or "Claude Code ended unexpectedly")
        if error and not self._stopping:
            if self.project.session and agent.lost_session(error + stderr) and not self._retried:
                self._retried, self.project.session = True, ""
                self._run(agent.prompt(*self._turn, history=self.messages[:-2]))
                return
            log.warning("agent: %s\n%s", error, stderr)
            self.answer["error"] = error
        if self._stopping:
            self.answer["stopped"] = True
        self.answer["files"] = new_files(self._before, self.project.results())
        self._preview()

    def _preview(self) -> None:
        """A model or plan handed over without any picture gets one drawn here."""
        files = self.answer["files"]
        drawable = [f for f in files if Path(f).suffix.lower() in (".stl", ".3mf", ".obj", ".dxf")]
        if not drawable or any(Path(f).suffix.lower() in IMAGE_TYPES for f in files) or not venv_python().exists():
            self._finish()
            return
        picture = str(Path(drawable[0]).with_suffix(".png"))
        self.activity = "Drawing a preview"
        self.emit("progress")
        argv = [str(venv_python()), str(toolbox_dir() / "render.py"), drawable[0], "-o", picture]
        if not drawable[0].lower().endswith(".dxf"):
            argv.append("--views")

        def drawn(ok, _stderr):
            if ok:
                files.insert(0, picture)
            self._finish()
        run_lines(host_cmd(argv, cwd=str(self.project.path)), lambda _line: None, drawn)

    def _finish(self) -> None:
        message, self.answer = self.answer, None
        message["blocks"] = [b for b in message["blocks"] if b["text"].strip()]
        message["seconds"] = round(time.time() - self.started)
        self.activity = ""
        if self.project.path.is_dir():  # it may have been deleted meanwhile
            self.project.append(message)
        self.emit("progress")
        self.emit("state")
