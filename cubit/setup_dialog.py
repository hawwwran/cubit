"""What the computer needs for the agent to work, and the one button that installs the
part that needs no password."""

from __future__ import annotations

from typing import Callable, Dict, Optional

from gi.repository import Adw, Gdk, Gtk, Pango

from . import agents
from .host import host_cmd
from .i18n import _
from .session import run_lines
from .toolbox import Status, setup_argv
from .zoom import sp

APPARMOR = """sudo tee /etc/apparmor.d/bwrap > /dev/null <<'EOF'
abi <abi/4.0>,
include <tunables/global>

profile bwrap /usr/bin/bwrap flags=(unconfined) {
  userns,
  include if exists <local/bwrap>
}
EOF
sudo systemctl reload apparmor"""

ROWS = (
    ("agent", "Agent", "Does the work"),
    ("login", "Signed in", "With your own account"),
    ("sandbox", "Protective sandbox", "Keeps the agent inside the project's folder"),
    ("python", "Measuring tools", "Reads the cubes, builds models and plans"),
)


# Turns off the AppArmor profile that lets bwrap make a sandbox but nothing inside it make another
NESTED = """for f in $(grep -lsE -d skip '^profile unpriv_bwrap ' /etc/apparmor.d/*); do
  sudo ln -sf "$f" /etc/apparmor.d/disable/ && sudo apparmor_parser -R "$f"
done"""

# How to get and sign in to each agent, and what its sandbox needs
COMMANDS = {
    "claude": {"agent": "curl -fsSL https://claude.ai/install.sh | bash", "login": "auth login", "sandbox": "sudo apt install bubblewrap socat"},
    "codex": {"agent": "npm install -g @openai/codex", "login": "login", "sandbox": "sudo apt install bubblewrap"},
}


def check(settings: Dict, done: Callable[[Status], None]) -> None:
    status = Status()
    run_lines(host_cmd(setup_argv("check", settings), agents.environment(settings)), status.feed, lambda _ok, _err: done(status))


class SetupDialog(Adw.Dialog):
    def __init__(self, status: Optional[Status], settings: dict, on_status: Callable[[Status], None]):
        super().__init__(title=_("Setup"), content_width=sp(560), content_height=sp(560))
        self.settings, self.on_status = settings, on_status
        self.installing = False
        page = Adw.PreferencesPage()
        self.group = Adw.PreferencesGroup(description=_("Cubit works with Claude Code or Codex on this computer; choose in Preferences. This is what it needs."))
        page.add(self.group)
        self.rows = {}
        for key, title, subtitle in ROWS:
            row = Adw.ActionRow(title=_(title), subtitle=_(subtitle))
            state = Gtk.Stack()
            state.add_named(Gtk.Spinner(spinning=True), "wait")
            state.add_named(Gtk.Image(icon_name="object-select-symbolic", css_classes=["success"]), "ok")
            state.add_named(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]), "fail")
            row.add_prefix(state)
            button = Gtk.Button(valign=Gtk.Align.CENTER, visible=False)
            button.connect("clicked", self._act, key)
            row.add_suffix(button)
            self.group.add(row)
            self.rows[key] = (row, state, button, subtitle)

        self.help = Adw.PreferencesGroup(title=_("Run this in a terminal"), visible=False)
        self.command = Gtk.Label(xalign=0, selectable=True, wrap=True, wrap_mode=Pango.WrapMode.CHAR, css_classes=["monospace", "card"])
        for side in ("top", "bottom", "start", "end"):
            getattr(self.command, f"set_margin_{side}")(0)
        self.help.add(self.command)
        copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text=_("Copy"), css_classes=["flat"])
        copy.connect("clicked", lambda *_a: Gdk.Display.get_default().get_clipboard().set(self.command.get_label()))
        self.help.set_header_suffix(copy)
        page.add(self.help)

        view = Adw.ToolbarView(content=page)
        header = Adw.HeaderBar()
        self.again = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=_("Check again"))
        self.again.connect("clicked", lambda *_a: self.recheck())
        header.pack_start(self.again)
        view.add_top_bar(header)
        self.set_child(view)
        if status:
            self.show_status(status)
        else:
            self.recheck()

    def recheck(self) -> None:
        for _row, state, button, _sub in self.rows.values():
            state.set_visible_child_name("wait")
            button.set_visible(False)
        check(self.settings, self._checked)

    def _checked(self, status: Status) -> None:
        self.on_status(status)
        self.show_status(status)

    def show_status(self, status: Status) -> None:
        self.status = status
        self.help.set_visible(False)
        self.agent = agents.current(self.settings, status)
        self.rows["agent"][0].set_title(agents.AGENTS[self.agent].NAME)
        for key, (row, state, button, subtitle) in self.rows.items():
            ok = status.checks.get(key, False)
            waits = key == "login" and not status.checks.get("agent")
            state.set_visible_child_name("ok" if ok else "fail")
            confined = key == "sandbox" and status.details.get(key) == "confined"
            row.set_subtitle(_("Cubit's own, because this system does not allow the agent's") if confined else _(subtitle))
            button.set_visible(not ok and not waits)
            button.set_label(_("Install") if key == "python" else _("How to fix"))
            button.set_css_classes(["suggested-action"] if key == "python" else [])

    def _act(self, _button, key: str) -> None:
        if key == "python":
            self.install()
            return
        command = COMMANDS[self.agent][key]
        if key == "login":
            command = f"{self.status.path or self.agent} {command}"
        elif key == "sandbox":
            command = {"blocked": APPARMOR, "nested": NESTED}.get(self.status.details.get("sandbox"), command)
        self._show_command(command)

    def _show_command(self, command: str) -> None:
        self.command.set_label(command)
        self.help.set_visible(True)

    def install(self) -> None:
        row, state, button, _subtitle = self.rows["python"]
        state.set_visible_child_name("wait")
        button.set_visible(False)
        self.again.set_sensitive(False)
        self.set_can_close(False)
        status = Status()

        def line(text):
            step = status.feed(text)
            if step:
                row.set_subtitle(_(step) + "…")

        def ended(_ok, stderr):
            self.again.set_sensitive(True)
            self.set_can_close(True)
            if "agent" in status.checks:  # it got to the closing check
                self._checked(status)
                return
            state.set_visible_child_name("fail")
            button.set_visible(True)
            if status.details.get("python") == "venv":
                row.set_subtitle(_("Python cannot create environments on this computer"))
                self._show_command("sudo apt install python3-venv")
            else:
                tail = [t for t in (stderr or "\n".join(status.log)).splitlines() if t.strip()]
                row.set_subtitle(_("Installation failed. Check the internet connection and try again.") + ("\n" + tail[-1][:200] if tail else ""))
        run_lines(host_cmd(setup_argv("install", self.settings), agents.environment(self.settings)), line, ended)
