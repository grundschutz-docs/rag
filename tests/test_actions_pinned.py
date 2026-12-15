"""Every GitHub Action is pinned to a commit, not to a tag.

A tag like actions/checkout@v7 can be moved to other code; whoever controls the action's repository then
controls every run, including the export job that pushes to main. A commit hash cannot be moved. Dependabot
updates pinned hashes like tags when the version comment follows ("@<hash> # v7.0.1"). Same rule as
scripts/tests/test_actions_gepinnt.py in the docs repository.
"""
import re
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
USES = re.compile(r"^\s*(?:-\s*)?uses:\s*(\S+)(.*)$", re.M)


def problems(text):
    out = []
    for target, rest in USES.findall(text):
        if target.startswith(("./", "docker://")):
            continue
        ref = target.partition("@")[2]
        if not re.fullmatch(r"[0-9a-f]{40}", ref):
            out.append(f"{target}: not pinned to a commit")
        elif not re.match(r"\s*#\s*v\d", rest):
            out.append(f"{target}: version comment (# vX.Y.Z) missing, Dependabot needs it")
    return out


class ActionsPinned(unittest.TestCase):
    def test_all_workflows(self):
        files = sorted(WORKFLOWS.glob("*.yml"))
        self.assertTrue(files)
        found = 0
        for f in files:
            text = f.read_text(encoding="utf-8")
            found += len(USES.findall(text))
            with self.subTest(file=f.name):
                self.assertEqual(problems(text), [])
        self.assertGreater(found, 3, "pattern no longer finds the uses: lines")

    def test_counter_examples(self):
        self.assertEqual(len(problems("      - uses: actions/checkout@v7\n")), 1)
        self.assertEqual(len(problems("      - uses: actions/checkout@" + "a" * 40 + "\n")), 1)
        self.assertEqual(problems("      - uses: actions/checkout@" + "a" * 40 + " # v7.0.1\n"), [])


if __name__ == "__main__":
    unittest.main()
