# Cubit

GTK 4 / libadwaita app in Python; `README.md` says what it does and which file does what.

- `agent.py` holds a promise to the user: Claude works without asking, but writes only in the
  project's folder and has no network. Never add a Bash allow rule (it lets commands leave the
  sandbox), settings sources or MCP servers there. `tests/test_core.py` checks this.
- No GTK in `projects.py`, `settings.py`, `paths.py`, `agent.py`, `toolbox.py`, `markup.py`, `host.py`.
- Every text the user sees goes through `_()` and has a Czech line in `i18n.py`.
- The skill in `toolbox/merici-kostka` is a copy; change it in measure-cube, then `tools/sync-skill.sh`.
- After a change to the interface, take pictures with `tools/shots.py` and look at them.
- Checks: `./run-tests.sh`.
