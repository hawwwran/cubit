# Cubit

GTK 4 / libadwaita app in Python; `README.md` says what it does and which file does what.

- `claude.py` and `codex.py` hold a promise to the user: the agent never asks for permission, but writes
  only in the project's folder and has no network. Never add a Bash allow rule for Claude Code (it lets
  commands leave the sandbox), and no settings sources, writable folders or MCP servers for either.
  The one exception is `toolbox/run-claude.sh`: where Claude Code's own sandbox cannot start, it allows
  Bash and sends every command through `toolbox/confine.py`. Neither goes without the other.
  `tests/test_core.py` and `tests/test_confine.py` check this. After a Claude Code update, check that
  `CLAUDE_CODE_SHELL_PREFIX` still gets every command, also those in the background. After a Codex update, look at `codex features list` for new ways out.
- `toolbox/measuring-cube/scripts/scene.py` is the app's, not part of the skill's instructions: `room.py` keeps it running while
  someone measures. After a change in it raise its `VERSION`, or projects keep the old result.
- What differs between the agents stays in their two modules, behind the interface in `agents.py`.
- No GTK in `projects.py`, `settings.py`, `paths.py`, `agent.py`, `agents.py`, `claude.py`, `codex.py`, `toolbox.py`, `markup.py`, `mesh.py`, `scene.py`, `shapes.py`, `picking.py`, `placing.py`, `turning.py`, `moving.py`, `history.py`, `importing.py`, `quality.py`, `archive.py`, `host.py`.
- English is the main language: file names, code, comments, the skill. Czech is a localization and lives in
  `i18n.py`, `[cs]` entries in `data/` and `*.cs.md`; what changes in English changes there too.
- Every text the user sees goes through `_()` and has a Czech line in `i18n.py`.
- The measuring skill is maintained in `toolbox/measuring-cube`. Its cube geometry and IDs must match
  `cube/generator`, which made the printed cubes.
- After a change to the interface, take pictures with `tools/shots.py` and look at them.
- Checks: `./run-tests.sh`.
