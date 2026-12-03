"""Predecessors are matched by UUID, and the export stops when UUIDs change."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import export  # noqa: E402


def control(cid, uuid, title):
    return {"id": cid, "title": title, "props": [{"name": "alt-identifier", "value": uuid}],
            "parts": [{"name": "statement", "prose": f"{title}."}]}


def catalog(*controls):
    return {"groups": [{"id": "G", "controls": list(controls)}]}


def mapping(*targets):
    maps = [{"relationship": "equal-to", "sources": [{"id-ref": f"OLD.{n}"}],
             "targets": [{"id-ref": i, "props": [{"name": "oscal_uuid", "value": u}]}]}
            for n, (i, u) in enumerate(targets)]
    return {"mapping-collection": {"mappings": [{"maps": maps}]}}


class Predecessors(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name) / "state.json"

    def test_reassigned_id_follows_the_uuid(self):
        # The mapping was made when "A" was G.1; today G.1 is something else and "A" is G.2.
        cat = catalog(control("G.1", "uuid-b", "B"), control("G.2", "uuid-a", "A"))
        self.assertEqual(export.build_predecessor_index(mapping(("G.1", "uuid-a")), cat), {"G.2": [("OLD.0", "equal-to")]})

    def test_new_missing_uuid_stops(self):
        with self.assertRaisesRegex(SystemExit, "newly missing"):
            export.build_predecessor_index(mapping(("G.1", "uuid-x")), catalog(control("G.1", "uuid-b", "B")))

    def test_known_missing_uuid_is_skipped_even_if_the_id_is_reused(self):
        known, old = next(iter(export.KNOWN_MISSING_UUIDS.items()))
        self.assertEqual(export.build_predecessor_index(mapping((old, known)), catalog(control(old, "uuid-b", "B"))), {})

    def test_swapped_uuids_stop_and_keep_the_state(self):
        m = mapping(("G.1", "uuid-a"), ("G.2", "uuid-b"))
        export.check_mapping_uuids(m, catalog(control("G.1", "uuid-a", "A"), control("G.2", "uuid-b", "B")), self.state)
        before = self.state.read_text()
        with self.assertRaisesRegex(SystemExit, "different UUID"):
            export.check_mapping_uuids(m, catalog(control("G.1", "uuid-b", "A"), control("G.2", "uuid-a", "B")), self.state)
        self.assertEqual(self.state.read_text(), before)


if __name__ == "__main__":
    unittest.main()
