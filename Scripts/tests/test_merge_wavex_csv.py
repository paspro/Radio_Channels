# SPDX-License-Identifier: GPL-3.0-only

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from merge_wavex_csv import HEADER, main, merge_directory

HEADER_LINE = ",".join(HEADER)


def write(path, *lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class MergeWaveXTests(unittest.TestCase):
    def test_merges_in_filename_order_and_skips_previous_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root / "b.csv", HEADER_LINE, "B1,145.50000,,FM,W,,,,Group,1,1")
            write(root / "A.csv", HEADER_LINE,
                  "A1,446.00625,446.00625,DMR,N,,,99,Group,1,1",
                  "A2,446.01875,0,FM,N,,,,Group,1,1")
            output = root / "combined_wavex.csv"

            with patch("sys.argv", ["merge_wavex_csv.py", str(root)]):
                self.assertEqual(main(), 0)
            with patch("sys.argv", ["merge_wavex_csv.py", str(root)]):
                self.assertEqual(main(), 0)

            self.assertEqual(output.read_text(encoding="utf-8").splitlines(), [
                HEADER_LINE,
                "A1,446.00625,446.00625,DMR,N,,,99,Group,1,1",
                "A2,446.01875,0,FM,N,,,,Group,1,1",
                "B1,145.50000,,FM,W,,,,Group,1,1",
            ])

    def test_reorders_columns_and_keeps_values_verbatim(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reordered = HEADER[1:] + HEADER[:1]
            (root / "a.csv").write_text(
                "\ufeff" + ",".join(reordered) + "\r\n"
                "149.025000,149.025000,DMR,N,,,1,Group,1,1,\"FN, D1\"\r\n\r\n",
                encoding="utf-8",
            )

            channels = merge_directory(root, root / "out.csv")

            self.assertEqual(channels, [[
                "FN, D1", "149.025000", "149.025000", "DMR", "N", "", "",
                "1", "Group", "1", "1",
            ]])

    def test_rejects_non_wavex_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root / "chirp.csv", "Location,Name,Frequency", "1,X,145.5")

            with self.assertRaisesRegex(ValueError, "not a WaveX CSV"):
                merge_directory(root, root / "out.csv")

    def test_rejects_more_than_radio_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            row = "C,145.50000,,FM,W,,,,Group,1,1"
            write(root / "a.csv", HEADER_LINE, *[row] * 2000)
            write(root / "b.csv", HEADER_LINE, *[row] * 2001)

            with self.assertRaisesRegex(ValueError, "4001 channels exceed"):
                merge_directory(root, root / "out.csv")


if __name__ == "__main__":
    unittest.main()
