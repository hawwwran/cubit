import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cubit import agent, claude, i18n  # noqa: E402


def constants(path, names):
    """String constants in module-level tables that reach _() through a variable."""
    out = set()
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in names:
            value = node.value
            if isinstance(value, ast.Dict):
                out |= {v.value for v in value.values}
            else:
                out |= {c.value for row in value.elts for c in row.elts if isinstance(c, ast.Constant) and " " in str(c.value) or str(getattr(c, "value", "")).istitle()}
    return out


class Translations(unittest.TestCase):
    def keys(self):
        found = {label for _pattern, label in agent._ACTIVITY} | {label for _id, label in claude.MODELS}
        for path in (ROOT / "cubit").glob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_":
                    found |= {c.value for c in ast.walk(node.args[0]) if isinstance(c, ast.Constant) and isinstance(c.value, str) and len(c.value) > 1}
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "attr", "") == "activity" and isinstance(node.value, ast.Constant):
                    found.add(node.value.value)
        found |= constants(ROOT / "cubit/widgets.py", ["KINDS"]) | constants(ROOT / "cubit/chat.py", ["IDEAS"]) | constants(ROOT / "cubit/setup_dialog.py", ["ROWS"])
        found |= {c.value for n in ast.parse((ROOT / "cubit/preferences.py").read_text()).body if getattr(getattr(n, "targets", [None])[0], "id", "") == "SKILL_STATES"
                  for row in n.value.values for c in (row.elts[0], row.elts[3])}
        found |= set(re.findall(r'^\s*return "([A-Z][^"]+)"', (ROOT / "cubit/agent.py").read_text(), re.M))
        found |= set(re.findall(r"::step ([A-Z][^\"]+)\"", (ROOT / "toolbox/setup.sh").read_text()))
        return {k for k in found if k} - {"TEXT"}

    def test_everything_is_in_czech(self):
        self.assertEqual(sorted(self.keys() - set(i18n.CS)), [])

    def test_placeholders_match(self):
        for english, czech in i18n.CS.items():
            self.assertEqual(sorted(re.findall(r"\{\w+\}", english)), sorted(re.findall(r"\{\w+\}", czech)), english)


if __name__ == "__main__":
    unittest.main()
