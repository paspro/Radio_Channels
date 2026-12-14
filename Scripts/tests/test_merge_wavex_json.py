# SPDX-License-Identifier: GPL-3.0-only

import json
import tempfile
import unittest
from pathlib import Path

from merge_wavex_json import DEFAULT_OUTPUT, merge_directory, merge_files


def _document(zone, channels, **overrides):
    document = {
        "format": "wavex-dm32-channel-manager",
        "version": 1,
        "firmware": "WaveX DM-32 1.5",
        "saved": "2026-12-14",
        "zones": [{"name": zone, "members": list(range(len(channels))), "x": None}],
        "records": [{"name": name, "rx": 446000000, "tx": 0} for name in channels],
        "rxg": [{"name": "", "tgs": []} for _ in range(16)],
        "memories": [],
        "memKnown": False,
        "identity": {"known": False, "call": ""},
        "contacts": [],
        "talkgroupNames": [],
        "base": None,
        "repeaters": [],
        "satellites": [],
        "position": None,
        "settings": {"version": "1.5", "rows": {}, "extra": {}},
        "bootPicture": None,
    }
    document.update(overrides)
    return document


def _write(path, document):
    path.write_text(json.dumps(document), encoding="utf-8")


class MergeWaveXJsonTests(unittest.TestCase):
    def test_merges_in_alphabetical_order_and_shifts_zone_members(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root / "b.json", _document("B", ["B1"]))
            _write(root / "A.json", _document("A", ["A1", "A2"]))
            _write(root / "c.json", _document("C", ["C1", "C2"], saved="2026-12-20"))
            output = root / DEFAULT_OUTPUT
            output.write_text("not json", encoding="utf-8")

            merged = merge_directory(root, output)

        self.assertEqual(
            [record["name"] for record in merged["records"]],
            ["A1", "A2", "B1", "C1", "C2"],
        )
        self.assertEqual(
            [(zone["name"], zone["members"]) for zone in merged["zones"]],
            [("A", [0, 1]), ("B", [2]), ("C", [3, 4])],
        )
        self.assertEqual(len(merged["rxg"]), 16)
        self.assertEqual(merged["saved"], "2026-12-20")
        self.assertEqual(merged["format"], "wavex-dm32-channel-manager")

    def test_files_mode_uses_argument_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root / "a.json", _document("A", ["A1"]))
            _write(root / "b.json", _document("B", ["B1"]))

            merged = merge_files([root / "b.json", root / "a.json"])

        self.assertEqual([zone["name"] for zone in merged["zones"]], ["B", "A"])
        self.assertEqual(merged["zones"][1]["members"], [1])

    def test_filled_rxg_slot_and_known_identity_win(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            filled = _document("B", ["B1"], identity={"known": True, "call": "X"})
            filled["rxg"][2] = {"name": "Local", "tgs": [262]}
            _write(root / "a.json", _document("A", ["A1"]))
            _write(root / "b.json", filled)

            merged = merge_directory(root, root / DEFAULT_OUTPUT)

        self.assertEqual(merged["rxg"][2], {"name": "Local", "tgs": [262]})
        self.assertEqual(merged["identity"]["call"], "X")

    def test_rejects_duplicate_zone_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root / "a.json", _document("Same", ["A1"]))
            _write(root / "b.json", _document("Same", ["B1"]))
            with self.assertRaisesRegex(ValueError, "zone name 'Same'"):
                merge_directory(root, root / DEFAULT_OUTPUT)

    def test_rejects_conflicting_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root / "a.json", _document("A", ["A1"]))
            other = _document("B", ["B1"])
            other["settings"]["version"] = "1.6"
            _write(root / "b.json", other)
            with self.assertRaisesRegex(ValueError, "settings.version"):
                merge_directory(root, root / DEFAULT_OUTPUT)

    def test_rejects_other_json_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write(root / "a.json", {"channels": []})
            with self.assertRaisesRegex(ValueError, "not a WaveX channel manager"):
                merge_directory(root, root / DEFAULT_OUTPUT)

    def test_rejects_zone_member_outside_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            document = _document("A", ["A1"])
            document["zones"][0]["members"] = [0, 1]
            _write(root / "a.json", document)
            with self.assertRaisesRegex(ValueError, "not in the file"):
                merge_directory(root, root / DEFAULT_OUTPUT)


if __name__ == "__main__":
    unittest.main()
