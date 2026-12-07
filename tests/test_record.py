"""Every record carries the catalog's UUID, which outlives a reassigned ID."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import export  # noqa: E402


class Record(unittest.TestCase):
    def test_uuid_comes_from_alt_identifier_not_from_the_id(self):
        control = {"id": "G.1", "title": "A", "props": [{"name": "alt-identifier", "value": "uuid-a"}],
                   "parts": [{"name": "statement", "prose": "A."}]}
        record = export.build_record(control, {}, {}, {}, {}, {}, {}, "2026-01-01T00:00:00Z")
        self.assertEqual(record["id"], "G.1")
        self.assertEqual(record["uuid"], "uuid-a")


if __name__ == "__main__":
    unittest.main()
