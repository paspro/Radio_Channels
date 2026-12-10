# SPDX-License-Identifier: GPL-3.0-only

import tempfile
import unittest
from pathlib import Path

from qdmr_to_radiofoundry import (
    BOOT_TEXT, CODEPLUG_SPAN, CONTACTS, GENERAL, LIST_COUNTS, ZONE_BITMAP, ZONE_DATA,
    ZONE_RECORD, channel_addr, convert,
)

YAML = """\
settings:
  defaultID: id1
  boot: {message1: Hello}
radioIDs:
  - dmr: {id: id1, name: Q0TEST, number: 2620001}
contacts:
  - dmr: {id: tg9, name: TG 9, type: GroupCall, number: 9}
groupLists:
  - {id: g1, name: Locals, contacts: [tg9]}
channels:
  - analog:
      id: rep
      name: A very long repeater name
      rxFrequency: 438.5
      txFrequency: 431.1
      power: High
      vox: off
      bandwidth: Wide
      rxTone: {ctcss: 88.5 Hz}
      txTone: {dcs: -23}
  - digital:
      id: dmr
      name: 201
      rxFrequency: 439.0
      txFrequency: 431.4
      power: !default ""
      colorCode: 1
      timeSlot: TS2
      contact: tg9
      groupList: g1
  - analog: {id: air, name: Tower, rxFrequency: 118.8, txFrequency: 118.8, rxOnly: false}
zones:
  - {id: z1, name: Home, A: [rep, dmr], B: [air]}
"""


class ConvertTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "in.yaml"
        source.write_text(YAML, encoding="utf-8")
        target = Path(tmp.name) / "out.bin"
        self.codeplug = convert(source, target)
        self.image = target.read_bytes()

    def channel(self, n):
        return self.image[channel_addr(n):channel_addr(n) + 56]

    def test_writes_full_span_with_used_channels_marked(self):
        self.assertEqual(len(self.image), CODEPLUG_SPAN)
        self.assertEqual(self.image[0x3780], 0b111)

    def test_encodes_analog_channel_record(self):
        r = self.channel(1)
        self.assertEqual(r[:16], b"A very long repe")
        self.assertEqual(r[0x10:0x18], bytes([0, 0, 0x85, 0x43, 0, 0, 0x11, 0x43]))
        self.assertEqual(r[0x18:0x1A], bytes([0, 9]))
        self.assertEqual(r[0x20:0x24], bytes([0x85, 0x08, 0x23, 0xC0]))
        self.assertEqual(r[0x33], 0x02)
        self.assertEqual(self.codeplug.notes["shortened"], 1)

    def test_encodes_dmr_channel_references(self):
        r = self.channel(2)
        self.assertEqual(r[:4], b"201\xff")
        self.assertEqual((r[0x18], r[0x19], r[0x2C], r[0x31]), (1, 0, 1, 0x40))
        self.assertEqual((r[0x2B], r[0x2E]), (1, 1))
        self.assertEqual(self.image[CONTACTS:CONTACTS + 24],
                         b"TG 9" + b"\xff" * 12 + bytes([0, 0, 0, 9, 0, 0, 0, 1]))
        self.assertEqual(self.image[LIST_COUNTS], 2)

    def test_air_band_channel_is_receive_only(self):
        self.assertEqual(self.channel(3)[0x33] & 0x04, 0x04)

    def test_splits_ab_zone_and_writes_general_settings(self):
        self.assertEqual(self.image[ZONE_BITMAP], 0b11)
        first = self.image[ZONE_DATA:ZONE_DATA + 22]
        self.assertEqual(first, b"Home A" + b"\xff" * 10 + bytes([1, 0, 2, 0, 0, 0]))
        second = ZONE_DATA + ZONE_RECORD
        self.assertEqual(self.image[second:second + 20], b"Home B" + b"\xff" * 10 + bytes([3, 0, 0, 0]))
        self.assertEqual(self.image[GENERAL:GENERAL + 12], b"Q0TEST\xff\xff" + bytes([0x02, 0x62, 0x00, 0x01]))
        self.assertEqual(self.image[BOOT_TEXT:BOOT_TEXT + 6], b"Hello\xff")


if __name__ == "__main__":
    unittest.main()
