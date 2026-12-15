"""The export changes only when the content changes.

The daily export stamped every record with the time of the run, so each run rewrote all 1,001 lines and the
bot committed daily without any change in the catalog (December 2026). The old stamp is now kept when the
records are otherwise equal.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import export  # noqa: E402


def write(path, records):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")


class GeneratedAt(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.file = Path(self.tmp.name) / "out.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_unchanged_content_keeps_the_old_stamp(self):
        write(self.file, [{"id": "A.1", "text": "x", "generated_at": "2026-12-01T06:30:00Z"}])
        self.assertEqual(export.unchanged_generated_at(self.file, [{"id": "A.1", "text": "x", "generated_at": None}]), "2026-12-01T06:30:00Z")

    def test_changed_content_gets_a_new_stamp(self):
        write(self.file, [{"id": "A.1", "text": "x", "generated_at": "2026-12-01T06:30:00Z"}])
        self.assertIsNone(export.unchanged_generated_at(self.file, [{"id": "A.1", "text": "y", "generated_at": None}]))
        self.assertIsNone(export.unchanged_generated_at(self.file, [{"id": "A.1", "text": "x"}, {"id": "A.2", "text": "z"}]))

    def test_no_file_or_mixed_stamps_get_a_new_stamp(self):
        self.assertIsNone(export.unchanged_generated_at(self.file, [{"id": "A.1"}]))
        write(self.file, [{"id": "A.1", "generated_at": "2026-12-01T06:30:00Z"}, {"id": "A.2", "generated_at": "2026-12-02T06:30:00Z"}])
        self.assertIsNone(export.unchanged_generated_at(self.file, [{"id": "A.1"}, {"id": "A.2"}]))


if __name__ == "__main__":
    unittest.main()
