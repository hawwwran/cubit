<img src="data/icons/hicolor/scalable/apps/com.hawwwran.cubit.svg" alt="Cubit's icon: a measuring cube" width="112" align="right">

# Cubit

Real dimensions, 3D models and floor plans from photos. Put a printed measuring cube in the
picture, drop the photos into a chat, say what you need. Claude Code or Codex on your own
computer does the work, asks when something is unclear, and sends back pictures and files.

![A 3D model of a table with its measured dimensions](data/screenshots/result.png)

- **Projects** on the left, a chat in the middle. Each project is a folder with its photos,
  conversation and results; its card tells how many photos, models and measurements it has. The photos' count
  is green, orange or red for what they are good for together, and the card of a project whose photos cannot be measured in is pink.
- **What the project holds** on the right, beside the chat, the photos and the 3D view alike: its photos, its
  models and what was measured. A click on a photo opens it, on a model its 3D view, on a measurement the photos
  with that measurement highlighted. A model that has no 3MF (STEP, STL, OBJ, GLB, SolidCraft) is shown in 3D all the same. Each one has a menu with what can be done with it, each part its own
  actions in its heading. A model that was made in several formats is one row, and saving it asks which format.
  A photo can be deleted there; the agent is told with the next message.
- **Photos are checked as you add them:** each one shows which cube is in it, or that none is, and a grade
  from 1 to 10 for how well it can be measured. Green is good, orange may make the results less exact, and in
  a red photo the agent does not measure. A click on the grade tells what lowers it and how to take a better one.
- **A note about the photos together:** under the photos, what the set is good for, and which photo more
  would help: one from another side when they are all taken from the same place, or a better one in place of a bad one.
- **A chat as in a messenger:** when the agent needs to know something, it asks and waits; the
  project then says *Waiting for your answer*, and the answers it offers can be clicked.
- **Nothing is lost** when the work fails or Cubit is closed: *Try again* goes on with it.
- **Results in the chat:** previews inline, models (STEP, STL, 3MF, SolidCraft) and plans
  (DXF) as cards with a save button.
- **3MF models in 3D:** shown with a picture in their colours; a click opens them over the whole
  window, to turn, move and zoom.
- **Photos** open over the whole window: arrows go to the next one, scrolling zooms, Escape closes.
- **Models in the photos:** the eye in the list on the right shows or hides each 3MF model; a click on it in
  the photo, or on its row in that list while the photos are open, chooses it, and the bar at the top then
  sets how transparent it is, or shows only its outline. The chosen one has its edges lit, and so has the one
  under the pointer; another click on its row lets it go. What the agent measured stands over the real thing, to see
  whether it is right. In a photo of another place, with the cube in it, a model can be put where it should
  stand, and it then stands in all the other photos that show the cube too.
- **Moving and turning them:** Move gives the chosen model an arrow for each axis and squares for two at once,
  Rotate three rings that catch at right angles and every 15°. With both off nothing is in the way. A tool that
  has nothing to work with is grey and says why: Move and Rotate without a chosen model, Measure in a photo
  without a cube. Height 0 is the bottom of the lowest cube, or of the one that is clicked; a grid shows
  that surface.
- **Undo and redo** in the photos, Ctrl+Z and Ctrl+Shift+Z: for placing and looks of the models, the measurements
  and the marks.
- **Four sizes of the interface:** 90, 100, 125 and 150 %. Ctrl with the mouse wheel or with + and − goes
  through them, Ctrl+0 back to 100 %, and *Preferences* has a slider for it. In a larger size the side panels
  fold away sooner, as they do in a narrower window.
- **Your own models:** add a STEP, STL, 3MF or OBJ file with the + in the list, or drop it on the window. STL
  and OBJ do not say their unit; Cubit takes millimetres and shows the size.
- **Pointing at things:** mark places in a photo and write about them by their numbers, for example what
  is wrong with the model there.
- **Measuring on photos:** distances, heights, angles and areas between any places that two photos show.
  Click a place; Cubit works out where all the photos were taken from and looks for the place in
  another one, beside the first. When it is not sure it asks you to point at the place there, on a line
  where it must be. Every number comes with how exact it is, and all of them are in the list on the right, each with a name
  (*Line 1* until you give it another with the pencil), to highlight, hide or remove. The list stays with the project; it can be copied as text, or sent to the agent with a message, whole or one measurement. On the plane of a side of a cube, which you choose, one photo is enough; what no other
  photo confirms is marked with ≈. An area is clicked corner by corner and closed at the first one; it comes with the length around it.
- **Whether it fits:** a measurement can end on a model that stands in the photo, at its corner, its edge or a
  point of its face. It then goes with the model: move the model and the number tells how much room is left.
- **Saving a photo with all that:** the models and measurements that are shown, drawn into the photo in its full size.
- **Measuring and cutting in 3D:** point at an edge, a face or a round part to see its length,
  area or diameter, and click two for the distance or angle between them. A cut shows the inside
  of the model, and what it cuts through can be measured too.
- Work goes on in one project while you look at another.
- **Projects as files:** *Export* in a project's menu saves it as one zip, with its photos, conversation,
  models and results. *Import project* in the main menu, or the file dropped on the list of projects, takes
  it in again as a new project, also on another computer.
- Czech on a Czech system, English elsewhere.

The cubes (100 mm, printed in two colours) are in [`cube/`](cube/): files to print, how to put
them together and the scripts that generate them.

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

On the first start *Setup* shows what is missing: the agent, being signed in to it, the
sandbox (`bubblewrap`, for Claude Code also `socat`) and the measuring tools, which it installs
itself into a Python environment of its own (about 200 MB to download). 3D models are
built with SolidCraft: the one installed on the computer, in any version, or one that *Setup*
downloads when there is none.

The agent is Claude Code if it is installed, else Codex; *Preferences* switches between them.
After a switch a project goes on where it was: the new agent is told the conversation so far.

*Preferences* also shows whether the agent itself has the measuring skill in the version that
belongs to this Cubit, and installs or updates it (`skills/measuring-cube` in the Claude Code
or Codex profile). Cubit does not need that: it is for measuring from photos in the agent
directly.

## What the agent may do

It asks about the work, but never for permission, so its limits are set in advance
(`cubit/claude.py`, `cubit/codex.py`), the same for both:

- Its shell commands run in the agent's own sandbox: they can write only to the project's
  folder and have no network. Claude Code's can also write to its own temporary folder,
  `/tmp/claude-<user id>`. For Codex, *Setup* tries the sandbox out.
- Some systems, Ubuntu and Zorin among them, do not let Claude Code's sandbox start. Cubit then uses
  its own (`toolbox/confine.py`), made with Landlock and seccomp, which need no permission and no
  change of the system. It has the same limits, with one exception: before Linux 6.12 a command can
  send signals to your other programs. Without either sandbox Claude Code does not start.
- Its file tools change files only in the project's folder.
- Your own settings, hooks, skills and MCP servers are left out.

It can read other files on the computer, and what it reads, your photos included, goes to
Anthropic or OpenAI under your account. Such a sandbox guards against mistakes, not against
someone who sets out to break it.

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
| `archive.py` | a project as one zip, and taking one in again: only what a project is made of |
| `agent.py` | what both agents share: instructions, the prompt, their work in the user's words |
| `claude.py`, `codex.py` | each agent's command line, limits and output |
| `agents.py` | their common interface, and which one is used |
| `toolbox.py`, `toolbox/` | the skill, its scripts, `with-solidcraft.sh` that hands the agent the installed SolidCraft, `setup.sh` that checks and prepares the computer, `skill.sh` that puts the skill into the agent |
| `detect.py`, `quality.py`, `setnote.py` | the cubes in a photo, its grade and the place of its camera, from the skill's script; what the grade means, and what the photos are good for together; the note that says so |
| `session.py` | one project's conversation and the run behind it |
| `mesh.py`, `scene.py`, `sceneview.py`, `viewer.py` | 3MF models: reading them, drawing them with OpenGL, the widget for it, the card and the page that show them |
| `shapes.py`, `picking.py` | The edges, faces and round parts of a model, its cuts, distances; what the pointer is at |
| `tools3d.py`, `marks.py` | The measuring and cutting tools of the viewer, and what they draw over the model |
| `gallery.py` | photos over the whole window, with room for tools |
| `placing.py`, `standing.py` | where a photo was taken from and a model stands in it, and one model drawn over the photos |
| `overlay.py` | the tool for the models over the photos |
| `shelf.py`, `listing.py`, `photolist.py`, `modellist.py`, `takenlist.py` | what a project holds, on the right of the window: the whole of it and who answers for it, what its parts have in common, and the photos, the models and the measurements |
| `moving.py`, `turning.py`, `handles.py` | the arrows and the rings: where they are and how far they were pulled, and drawing them |
| `exporting.py` | saving a photo with what the tools show over it |
| `history.py` | undo and redo for the tools over the photos |
| `importing.py` | adding the user's own models, and making a 3MF of a model of another kind, to look at |
| `modelpicture.py` | a picture for a model that brings none, drawn once and kept with the project |
| `zero.py` | the cube whose bottom is height 0 in a photo, and the grid on that surface |
| `zoom.py`, `zoom.css` | the size of the whole interface: the text scale, the app's stylesheet with its lengths multiplied, the wheel and the keys; the toolkit's own controls at another size |
| `onphoto.py`, `beside.py` | measuring on photos: the tool, the second photo beside |
| `measuring.py`, `room.py` | what is being measured and what has been, and the script `scene.py` that knows where the photos were taken from |
| `pins.py` | marking places in a photo for the agent |
| `window.py`, `chat.py`, `composer.py`, `widgets.py`, `setup_dialog.py`, `preferences.py` | the interface |
| `i18n.py` | Czech |

- `./run-tests.sh` runs the tests; `tests/fake-claude` and `tests/fake-codex` stand in for the agents.
- `tools/shots.py OUTDIR empty compose chat question` takes pictures of the real window under Xvfb.
- A new module goes into `cubit/meson.build` too; a test checks that.

## Release

Through Project Manager (`.project-manager/release`): it bumps the version, tags it, builds
the Flatpak and publishes it to hwnhub with a GitHub release.

GPL-3.0-or-later.
