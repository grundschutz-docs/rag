"""rag reads the BSI's files only from a state released by grundschutz-docs/catalog (its ADR 0005 and 0006)."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import export  # noqa: E402
import read_freigabe  # noqa: E402  (reader/, put on the path by export)

# A checkout of catalog: in CI the workflow passes it, locally the sibling folder is used if it exists.
CATALOG = Path(os.environ.get("CATALOG_CHECKOUT", ROOT.parent / "Grundschutz-Catalog"))
FOLDER = CATALOG / "conformance" / "states" / "freigabe"
# Where CI names a checkout, it must be there: a test skipped for a missing folder would pass silently.
if os.environ.get("CATALOG_CHECKOUT") and not (CATALOG / ".git").exists():
    raise RuntimeError(f"CATALOG_CHECKOUT={CATALOG} is set, but there is no checkout of grundschutz-docs/catalog")


class Need(unittest.TestCase):
    def test_the_need_is_exactly_what_the_export_reads(self):
        need = read_freigabe.read_need(str(export.NEED_FILE))
        used = {export.CATALOG_PATH, export.MAPPING_PATH, export.BASETHREATS_PATH, export.TAGS_PATH}
        self.assertEqual(set(need), used)

    def test_old_variables_stop_the_export(self):
        with mock.patch.dict(os.environ, {"GRUNDSCHUTZPP_CATALOG": "/somewhere/catalog.json"}):
            with self.assertRaises(SystemExit) as cm:
                export.read_released_state()
        self.assertIn("no longer read", str(cm.exception))

    def test_records_name_the_released_state(self):
        control = {"id": "G.1", "title": "A", "parts": [{"name": "statement", "prose": "A."}]}
        herkunft = {"freigabe": "fg1:" + "a" * 64, "bsi_commit": "b" * 40, "fb1": "fb1:" + "c" * 64}
        record = export.build_record(control, {}, {}, {}, {}, {}, {}, None, herkunft)
        self.assertEqual({k: record[k] for k in herkunft}, herkunft)


@unittest.skipUnless((CATALOG / ".git").exists(), "no checkout of grundschutz-docs/catalog next to this repository")
class Copy(unittest.TestCase):
    def test_the_reader_is_a_version_of_catalogs(self):
        """reader/read_freigabe.py equals the file at some commit on catalog's main (its specification, section 9)."""
        def git(*args):
            return subprocess.run(["git", "-C", str(CATALOG), *args], capture_output=True, text=True, check=True).stdout
        data = (ROOT / "reader" / "read_freigabe.py").read_bytes()
        blob = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        ref = os.environ.get("CATALOG_MAIN", "origin/main")
        commits = git("log", "--format=%H", ref, "--", "reader/read_freigabe.py").split()
        self.assertTrue(commits, f"no history of reader/read_freigabe.py on {ref}; is the checkout shallow?")
        blobs = {git("rev-parse", f"{c}:reader/read_freigabe.py").strip() for c in commits}
        self.assertIn(blob, blobs, "reader/read_freigabe.py is not a version from catalog's main; copy it unchanged")


@unittest.skipUnless((FOLDER / "freigabe.json").exists(), "no released state of catalog next to this repository")
class ReleasedState(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.folder = self.tmp / "freigabe"
        shutil.copytree(FOLDER, self.folder)

    def test_a_changed_byte_stops_the_export_before_it_writes(self):
        tags = self.folder / export.TAGS_PATH
        data = bytearray(tags.read_bytes())
        data[-2] ^= 1  # same size, one bit
        tags.write_bytes(bytes(data))
        out = self.tmp / "out.jsonl"
        with mock.patch.object(export, "FREIGABE_DIR", self.folder), mock.patch.object(export, "OUT_FILE", out):
            with self.assertRaises(SystemExit) as cm:
                export.export()
        self.assertIn("SHA-256", str(cm.exception))
        self.assertFalse(out.exists())

    def test_a_link_out_of_the_folder_stops_the_export(self):
        cat = self.folder / export.CATALOG_PATH
        outside = self.tmp / "catalog.json"
        shutil.copy(cat, outside)
        cat.unlink()
        os.symlink(outside, cat)
        with mock.patch.object(export, "FREIGABE_DIR", self.folder):
            with self.assertRaises(SystemExit):
                export.read_released_state()


if __name__ == "__main__":
    unittest.main()
