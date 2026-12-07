"""Only points that index.py created for a vanished control may be deleted."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prune import point_id_for, stale_point_ids, too_many  # noqa: E402


def ours(control_id):
    return point_id_for(control_id), {"id": control_id}


class Stale(unittest.TestCase):
    def test_vanished_control_is_selected_and_current_one_is_kept(self):
        points = [ours("G.1"), ours("G.2")]
        self.assertEqual(stale_point_ids(points, {"G.1"}), [point_id_for("G.2")])

    def test_foreign_points_are_never_selected(self):
        # Own policies in the same collection: other point IDs, even if a payload looks like a control.
        points = [
            (1, {"id": "G.2"}),
            ("00000000-0000-0000-0000-000000000001", {"id": "G.2"}),
            ("00000000-0000-0000-0000-000000000002", {"title": "our backup policy"}),
            ("00000000-0000-0000-0000-000000000003", {"id": 7}),
            ("00000000-0000-0000-0000-000000000004", None),
        ]
        self.assertEqual(stale_point_ids(points, {"G.1"}), [])

    def test_point_id_does_not_change(self):
        # A new value would orphan every point in every existing collection.
        self.assertEqual(point_id_for("GC.1.1"), "7f9f005e-1898-5633-8db0-ecc0dc7aefa8")


class Limit(unittest.TestCase):
    def test_a_normal_catalog_change_passes(self):
        self.assertFalse(too_many(11, 1001))

    def test_a_cut_off_file_stops(self):
        self.assertTrue(too_many(991, 10))

    def test_the_limit_is_ten_percent(self):
        self.assertFalse(too_many(100, 1000))
        self.assertTrue(too_many(101, 1000))


if __name__ == "__main__":
    unittest.main()
