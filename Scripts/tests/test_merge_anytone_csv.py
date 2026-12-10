# SPDX-License-Identifier: GPL-3.0-only

import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from merge_anytone_csv import main, merge_directory

CHANNEL_HEADER = ["No.", "Channel Name", "Receive Frequency", "Transmit Frequency",
                  "Scan List"]
ZONE_HEADER = ["No.", "Zone Name", "Zone Channel Member",
               "Zone Channel Member RX Frequency", "Zone Channel Member TX Frequency"]
SCAN_HEADER = ["No.", "Scan List Name", "Scan Channel Member",
               "Scan Channel Member RX Frequency", "Scan Channel Member TX Frequency"]
FM_HEADER = ["No.", "Frequency[MHz]", "Scan", "Name"]
AIR_HEADER = ["No.", "Frequency[MHz]", "Name"]


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, quoting=csv.QUOTE_ALL)
        writer.writerow(header)
        writer.writerows(rows)


def write_set(root, prefix, channels, scan_list="None", zone=True, scan=True):
    """Write PREFIX-*.CSV files; channels are (name, frequency) pairs."""
    write_csv(root / f"{prefix}-Channel.CSV", CHANNEL_HEADER,
              [["99", name, freq, freq, scan_list] for name, freq in channels])
    members = ["|".join(name for name, _ in channels),
               "|".join(freq for _, freq in channels),
               "|".join(freq for _, freq in channels)]
    if zone:
        write_csv(root / f"{prefix}-DMRZone.CSV", ZONE_HEADER, [["7", prefix, *members]])
    if scan:
        write_csv(root / f"{prefix}-ScanList.CSV", SCAN_HEADER, [["7", prefix, *members]])


class MergeDirectoryTests(unittest.TestCase):
    def test_merges_sets_in_filename_order_and_renumbers_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_set(root, "beta", [("B1", "446.10000")], scan_list="beta")
            write_set(root, "Alpha", [("A1", "446.00000"), ("A2", "446.01000")])
            write_set(root, "gamma", [("G1", "446.20000")], zone=False, scan=False)

            merged = merge_directory(root)

            header, channels = merged["channels"]
            self.assertEqual(header, CHANNEL_HEADER)
            self.assertEqual([(r["No."], r["Channel Name"]) for r in channels],
                             [("1", "A1"), ("2", "A2"), ("3", "B1"), ("4", "G1")])
            for file_type, name_column in (("zones", "Zone Name"),
                                           ("scanlists", "Scan List Name")):
                self.assertEqual(
                    [(r["No."], r[name_column]) for r in merged[file_type][1]],
                    [("1", "Alpha"), ("2", "beta")],
                )

    def test_rerun_ignores_previous_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_set(root, "a", [("A1", "446.00000")])
            for _ in range(2):
                with patch("sys.argv", ["merge_anytone_csv.py", str(root)]), \
                        redirect_stdout(io.StringIO()):
                    self.assertEqual(main(), 0)

            with (root / "Channel.CSV").open(newline="", encoding="utf-8") as handle:
                self.assertEqual(len(list(csv.DictReader(handle))), 1)

    def test_merges_fm_and_airband_lists_keeping_one_vfo_row(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for prefix, rows in (("b", [["1", "100.700", "Add", "B1"]]),
                                 ("a", [["1", "87.900", "Add", "A1"],
                                        ["2", "88.600", "Del", "A2"]])):
                write_csv(root / f"{prefix} broadcast.CSV", FM_HEADER,
                          [*rows, ["101", f"{prefix}.0", "Del", "VFO"]])
                write_csv(root / f"{prefix} air.csv", AIR_HEADER,
                          [["1", "121.5000", f"{prefix.upper()}1".ljust(16)],
                           ["257", f"{prefix}.0", "VFO".ljust(16)]])

            merged = merge_directory(root)

            self.assertNotIn("channels", merged)
            self.assertEqual(
                [(r["No."], r["Name"], r["Frequency[MHz]"]) for r in merged["fm"][1]],
                [("1", "A1", "87.900"), ("2", "A2", "88.600"), ("3", "B1", "100.700"),
                 ("101", "VFO", "a.0")],
            )
            self.assertEqual(
                [(r["No."], r["Name"].strip()) for r in merged["airband"][1]],
                [("1", "A1"), ("2", "B1"), ("257", "VFO")],
            )

    def test_rejects_inconsistent_inputs(self):
        cases = {
            "duplicate Channel Name 'X1'": lambda root: (
                write_set(root, "a", [("X1", "446.00000")]),
                write_set(root, "b", [("X1", "446.00000")]),
            ),
            "unknown channel 'Missing'": lambda root: (
                write_set(root, "a", [("A1", "446.00000")], zone=False),
                write_csv(root / "a-DMRZone.CSV", ZONE_HEADER,
                          [["1", "Z", "Missing", "446.00000", "446.00000"]]),
            ),
            "frequency of 'A1'": lambda root: (
                write_set(root, "a", [("A1", "446.00000")], zone=False),
                write_csv(root / "a-DMRZone.CSV", ZONE_HEADER,
                          [["1", "Z", "A1", "446.50000", "446.00000"]]),
            ),
            "has 51 channels": lambda root: write_set(
                root, "a", [(f"A{i}", "446.00000") for i in range(51)], zone=False),
            "at most 100": lambda root: write_csv(
                root / "a.CSV", FM_HEADER,
                [["1", "88.000", "Add", f"F{i}"] for i in range(101)]),
            "duplicate Name 'X'": lambda root: (
                write_csv(root / "a.CSV", AIR_HEADER, [["1", "121.5000", "X   "]]),
                write_csv(root / "b.CSV", AIR_HEADER, [["1", "123.1000", "X"]]),
            ),
            "unknown scan list 'Other'": lambda root: write_set(
                root, "a", [("A1", "446.00000")], scan_list="Other"),
            "no matching": lambda root: (
                write_set(root, "a", [("A1", "446.00000")]),
                (root / "a-DMRZone.CSV").rename(root / "b-DMRZone.CSV"),
            ),
            "columns differ": lambda root: (
                write_set(root, "a", [("A1", "446.00000")]),
                write_csv(root / "b-Channel.CSV", CHANNEL_HEADER[:-1],
                          [["1", "B1", "446.1", "446.1"]]),
            ),
        }
        for message, setup in cases.items():
            with self.subTest(message=message), \
                    tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                setup(root)
                with self.assertRaisesRegex(ValueError, message):
                    merge_directory(root)


if __name__ == "__main__":
    unittest.main()
