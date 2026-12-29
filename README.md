<img src="data/icons/hicolor/scalable/apps/com.hawwwran.cubit.svg" alt="Cubit's icon: a measuring cube" width="112" align="right">

# Cubit

Real dimensions, 3D models and floor plans from photos. Put a printed measuring cube in the
picture, drop the photos into a chat, say what you need. Claude Code on your own computer
does the work, and the results come back as pictures and files.

![A 3D model of a table with its measured dimensions](data/screenshots/result.png)

- **Projects** on the left, a chat on the right. Each project is a folder with its photos,
  conversation and results.
- **Photos are checked as you add them:** each one shows which cube is in it, or that none is.
- **Results in the chat:** previews inline, models (STEP, STL, 3MF, SolidCraft) and plans
  (DXF) as cards with a save button.
- Work goes on in one project while you look at another.
- Czech on a Czech system, English elsewhere.

The cubes (100 mm, printed in two colours) and the measuring skill come from the
measure-cube project.

## Install

From the hwnhub channel, once a version is released there:

```bash
flatpak install --user https://hawwwran.github.io/hwnhub/com.hawwwran.cubit.flatpakref
```

From a checkout, without Flatpak (libadwaita 1.5 or newer):

```bash
./install.sh        # and ./uninstall.sh
python3 -m cubit    # or just run it from here
```

On the first start *Setup* shows what is missing: Claude Code, being signed in to it, the
sandbox (`bubblewrap` and `socat`) and the measuring tools, which it installs itself into a
Python environment of its own (about 200 MB to download, SolidCraft's engine included).

## What Claude may do

It works without asking, so its limits are set in advance (`cubit/agent.py`):

- Its shell commands run in Claude Code's sandbox: they can write only to the project's
  folder and have no network. Without a working sandbox it does not start.
- Its file tools change files only in the project's folder.
- Your own Claude Code settings, hooks and MCP servers are left out.

It can read other files on the computer, and what it reads, your photos included, goes to
Claude under your account. Anthropic itself does not call this sandbox a security boundary:
it guards against mistakes, not against someone who sets out to break it.

## Where things are

| | Flatpak | From a checkout |
|---|---|---|
| Projects | `~/.var/app/com.hawwwran.cubit/data/cubit/projects/` | `~/.local/share/cubit/projects/` |
| Tools and Python environment | `toolbox/` and `venv/` beside `projects/` | the same |
| Settings | `~/.var/app/com.hawwwran.cubit/config/cubit/settings.json` | `~/.config/cubit/settings.json` |

## For development

| File | What it does |
|---|---|
| `projects.py`, `settings.py`, `paths.py` | what is on disk |
| `agent.py` | Claude Code's command line, limits, instructions and output |
| `toolbox.py`, `toolbox/` | the skill, its scripts, `setup.sh` that checks and prepares the computer |
| `session.py` | one project's conversation and the run behind it |
| `window.py`, `chat.py`, `composer.py`, `widgets.py`, `setup_dialog.py`, `preferences.py` | the interface |
| `i18n.py` | Czech |

- `./run-tests.sh` runs the tests; `tests/fake-claude` stands in for Claude Code.
- `tools/shots.py OUTDIR empty compose chat` takes pictures of the real window under Xvfb.
- `tools/sync-skill.sh` copies the skill from `../measure-cube`, where it is maintained.
- A new module goes into `cubit/meson.build` too; a test checks that.

## Release

Through Project Manager (`.project-manager/release`): it bumps the version, tags it, builds
the Flatpak and publishes it to hwnhub with a GitHub release.

GPL-3.0-or-later.
