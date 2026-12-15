"""A control without UUID never collects mapping targets.

A control without alt-identifier sat under the key None, and every mapping target without UUID (16 for
VRB.1.2 today) would have attached to it silently, instead of stopping the export. No control lacks a UUID
today; this guards the case.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import export  # noqa: E402


class ControlWithoutUuid(unittest.TestCase):
    CATALOG = {"groups": [{"id": "VRB", "controls": [
        {"id": "VRB.1.1", "props": [{"name": "alt-identifier", "value": "uuid-1"}]},
        {"id": "VRB.9.9"},  # no UUID
    ]}]}

    @staticmethod
    def mapping(*targets):
        maps = [{"sources": [{"id-ref": f"OLD.{i}.A1"}], "targets": [t], "relationship": "equivalent-to"} for i, t in enumerate(targets)]
        return {"mapping-collection": {"mappings": [{"maps": maps}]}}

    def test_target_without_uuid_does_not_attach_to_a_control_without_uuid(self):
        index = export.build_predecessor_index(self.mapping({"id-ref": "VRB.1.2"}), self.CATALOG)
        self.assertNotIn("VRB.9.9", index)
        self.assertEqual(index, {})

    def test_target_with_uuid_still_attaches(self):
        index = export.build_predecessor_index(
            self.mapping({"id-ref": "VRB.1.1", "props": [{"name": "alt-identifier", "value": "uuid-1"}]}), self.CATALOG
        )
        self.assertEqual(index, {"VRB.1.1": [("OLD.0.A1", "equivalent-to")]})

    def test_unknown_target_without_uuid_still_stops(self):
        with self.assertRaises(SystemExit):
            export.build_predecessor_index(self.mapping({"id-ref": "XYZ.1"}), self.CATALOG)

    def test_fingerprints_skip_controls_without_uuid(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            export.check_mapping_uuids(self.mapping({"id-ref": "VRB.1.1", "props": [{"name": "alt-identifier", "value": "uuid-1"}]}), self.CATALOG, state)
            self.assertEqual(list(json.loads(state.read_text())), ["uuid-1"])


if __name__ == "__main__":
    unittest.main()
