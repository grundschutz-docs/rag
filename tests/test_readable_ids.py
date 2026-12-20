"""The readable identifier survives the BSI's change to `_<uuid>` as `id`, and a wrong export stops.

On 2026-12-18 (BSI commit 6d4a2b8) every group and control got "_<uuid>" as `id`; the readable identifier moved to
the prop `label`. The export kept reading `id`: all records got a UUID as ID, their texts started with it, and the
links to the site did not exist. No test noticed, the daily workflow committed the result.
"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import export  # noqa: E402

G_UUID = "b843af63-e2a3-4dcd-ab8e-fe66dde9b138"
C1_UUID = "80351189-6ffc-495e-a995-6219b9704724"
C2_UUID = "11111111-2222-4333-8444-555555555555"
P_ID = "_1334b334-6fad-4595-97eb-3bb27c13e64b"


def node(uuid, label, **extra):
    return {"id": f"_{uuid}", "title": f"Title {label}", "props": [
        {"name": "label", "value": label}, {"name": "alt-identifier", "value": uuid}], **extra}


def new_format_catalog():
    child = node(C2_UUID, "GC.1.1.1", parts=[{"name": "statement", "prose": "Child."}])
    parent = node(C1_UUID, "GC.1.1", controls=[child], params=[{"id": P_ID, "label": "a standard"}],
                  parts=[{"name": "statement", "prose": f"Use {{{{ insert: param, {P_ID} }}}}."}])
    return {"groups": [node(G_UUID, "GC", controls=[parent])]}


def old_format_catalog():
    return {"groups": [{"id": "GC", "title": "Group", "controls": [
        {"id": "GC.1.1", "title": "A", "props": [{"name": "alt-identifier", "value": C1_UUID}]}]}]}


def record(**overrides):
    r = {"id": "GC.1.1", "uuid": C1_UUID, "group_id": "GC", "text": "GC.1.1 – A\n\nMUSS x",
         "source_url": f"{export.SITE_URL}/grundschutzpp/gc/#GC.1.1"}
    r.update(overrides)
    return r


class NormalizeBsiFormat(unittest.TestCase):
    def test_new_format_gets_readable_ids_at_every_level(self):
        result = export.normalize_bsi_format(new_format_catalog())
        group = result["groups"][0]
        self.assertEqual(group["id"], "GC")
        self.assertEqual(group["controls"][0]["id"], "GC.1.1")
        self.assertEqual(group["controls"][0]["controls"][0]["id"], "GC.1.1.1")

    def test_uuid_stays_in_alt_identifier(self):
        result = export.normalize_bsi_format(new_format_catalog())
        self.assertEqual(export.prop_value(result["groups"][0]["controls"][0], "alt-identifier"), C1_UUID)

    def test_parameters_keep_their_id_so_placeholders_still_resolve(self):
        result = export.normalize_bsi_format(new_format_catalog())
        index = export.build_params_index(result)
        text = export.substitute_params(f"Use {{{{ insert: param, {P_ID} }}}}.", index)
        self.assertEqual(text, "Use [a standard].")

    def test_input_is_not_changed(self):
        catalog = new_format_catalog()
        before = copy.deepcopy(catalog)
        export.normalize_bsi_format(catalog)
        self.assertEqual(catalog, before)

    def test_old_format_comes_back_as_the_same_object(self):
        catalog = old_format_catalog()
        self.assertIs(export.normalize_bsi_format(catalog), catalog)

    def test_full_record_has_readable_id_group_and_working_link(self):
        catalog = export.normalize_bsi_format(new_format_catalog())
        control = catalog["groups"][0]["controls"][0]
        record = export.build_record(control, export.build_control_index(catalog), {}, {}, {}, {}, {}, None)
        self.assertEqual(record["id"], "GC.1.1")
        self.assertEqual(record["group_id"], "GC")
        self.assertEqual(record["source_url"], f"{export.SITE_URL}/grundschutzpp/gc/#GC.1.1")
        self.assertTrue(record["text"].startswith("GC.1.1 – "))

    def stops(self, catalog, fragment):
        with self.assertRaises(SystemExit) as caught:
            export.normalize_bsi_format(catalog)
        self.assertIn(fragment, str(caught.exception))

    def test_stops_without_label(self):
        catalog = new_format_catalog()
        catalog["groups"][0]["controls"][0]["props"] = [{"name": "alt-identifier", "value": C1_UUID}]
        self.stops(catalog, "not exactly one label")

    def test_stops_with_two_labels(self):
        catalog = new_format_catalog()
        catalog["groups"][0]["controls"][0]["props"].append({"name": "label", "value": "GC.9.9"})
        self.stops(catalog, "not exactly one label")

    def test_stops_when_id_is_not_the_uuid(self):
        catalog = new_format_catalog()
        catalog["groups"][0]["controls"][0]["id"] = "_00000000-0000-4000-8000-000000000000"
        self.stops(catalog, "id is not _<alt-identifier>")

    def test_stops_when_an_identifier_occurs_twice(self):
        catalog = new_format_catalog()
        catalog["groups"][0]["controls"][0]["controls"][0]["props"][0]["value"] = "GC.1.1"
        self.stops(catalog, "occurs twice")

    def test_stops_on_a_mix_of_both_formats(self):
        catalog = new_format_catalog()
        catalog["groups"][0]["controls"][0]["id"] = "GC.1.1"
        self.stops(catalog, "id is not _<alt-identifier>")


class CheckRecords(unittest.TestCase):
    def test_good_records_pass(self):
        export.check_records([record(), record(id="GC.1.2", uuid=C2_UUID, text="GC.1.2 – B",
                                               source_url=f"{export.SITE_URL}/grundschutzpp/gc/#GC.1.2")])

    def stops(self, records, fragment, previous=None):
        with self.assertRaises(SystemExit) as caught:
            export.check_records(records, previous)
        self.assertIn(fragment, str(caught.exception))

    def test_stops_on_a_uuid_as_id(self):
        self.stops([record(id=f"_{C1_UUID}")], "not a readable identifier")

    def test_stops_on_a_missing_id(self):
        self.stops([record(id=None)], "not a readable identifier")

    def test_stops_on_a_duplicate_id(self):
        self.stops([record(), record(uuid=C2_UUID)], "id occurs twice")

    def test_stops_on_a_missing_uuid(self):
        self.stops([record(uuid=None)], "no uuid")

    def test_stops_on_a_duplicate_uuid(self):
        self.stops([record(), record(id="GC.1.2", text="GC.1.2 – B",
                                     source_url=f"{export.SITE_URL}/grundschutzpp/gc/#GC.1.2")], "occurs twice")

    def test_stops_on_a_group_id_that_is_a_uuid(self):
        self.stops([record(group_id=f"_{G_UUID}")], "group_id")

    def test_stops_when_the_text_does_not_start_with_the_id(self):
        self.stops([record(text=f"_{C1_UUID} – A")], "text does not start")

    def test_stops_on_a_link_with_the_wrong_form(self):
        self.stops([record(source_url=f"{export.SITE_URL}/grundschutzpp/_{G_UUID}/#_{C1_UUID}")], "source_url")

    def test_stops_on_a_missing_link(self):
        self.stops([record(source_url=None)], "source_url")

    def test_stops_when_the_anchor_is_another_id(self):
        self.stops([record(source_url=f"{export.SITE_URL}/grundschutzpp/gc/#GC.9.9")], "source_url")

    def test_stops_when_far_fewer_records_than_before(self):
        self.stops([record()], "the file it replaces has 100", previous=100)

    def test_a_small_drop_passes(self):
        export.check_records([record()], 1)


if __name__ == "__main__":
    unittest.main()
