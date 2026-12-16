# SPDX-License-Identifier: GPL-3.0-only

import tempfile
import unittest
import zlib
from pathlib import Path

from qdmr_to_radiofoundry import (
    BOOT_TEXT, CODEPLUG_SPAN, CONTACTS, GENERAL, LIST_COUNTS, ZONE_BITMAP, ZONE_DATA,
    ZONE_RECORD, channel_addr, convert,
)

KV_ADDR = 0xE000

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

    def test_no_modes_leave_the_settings_area_erased(self):
        self.assertEqual(set(self.image[KV_ADDR:KV_ADDR + 0x1000]), {0xFF})


YSF_YAML = """\
radioFoundry:
  systems:
    - {id: sys1, type: T3, name: Trunk}
  modeSettings:
    YSF: {callsign: q0test}
channels:
  - digital:
      id: ysf
      name: YSF-DB0MTZ
      rxFrequency: 439.1625 MHz
      txFrequency: 431.5625 MHz
      rxOnly: false
      colorCode: 1
      timeSlot: TS1
      radioFoundry:
        mode: YSF
        transmit: false
        fallback: plain
        settings: {txDgid: 12, rxDgid: 34, txVw: true}
  - analog:
      id: own
      name: YSF-OWN
      rxFrequency: 145.6875
      txFrequency: 145.0875
      radioFoundry: {mode: YSF, ownFrequencies: true, settings: {txDgid: 120}}
  - analog: {id: plain, name: FM-PLAIN, rxFrequency: 145.5, txFrequency: 145.5}
  - digital:
      id: crc
      name: DMR-CRC
      rxFrequency: 439.0
      txFrequency: 431.4
      radioFoundry: {mode: T3, acceptInvalidCrc: true}
zones:
  - {id: z1, name: YSF, A: [ysf, own, plain, crc], B: []}
"""


def fnv_check(name):
    """Name check written out from the spec: FNV-1a 32 over 16 octets, 0xFF-padded name."""
    data = name.encode("ascii")[:16].ljust(16, b"\xff")
    h = 0x811C9DC5
    ended = False
    for x in data:
        ended = ended or x in (0, 0xFF)
        h = ((h ^ (0 if ended else x)) * 0x01000193) % 2**32
    return (h ^ (h >> 16)) & 0xFFFF


class YsfTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "in.yaml"
        source.write_text(YSF_YAML, encoding="utf-8")
        target = Path(tmp.name) / "out.bin"
        self.codeplug = convert(source, target)
        self.image = target.read_bytes()
        area = self.image[KV_ADDR:KV_ADDR + 0x1000]
        self.area = area
        length = int.from_bytes(area[6:8], "little")
        data = area[16:16 + length]
        self.crc_ok = zlib.crc32(data) == int.from_bytes(area[8:12], "little")
        self.entries = {}
        at = 0
        while at < length:
            key = int.from_bytes(data[at:at + 2], "little")
            size = int.from_bytes(data[at + 2:at + 4], "little")
            self.entries[key] = data[at + 4:at + 4 + size]
            at += 4 + size

    def channel(self, n):
        return self.image[channel_addr(n):channel_addr(n) + 56]

    def test_area_header_and_crc(self):
        self.assertEqual(self.area[:6], b"RFKV" + bytes([1, 16]))
        self.assertEqual(self.area[12:16], bytes(4))
        self.assertTrue(self.crc_ok)
        self.assertEqual(list(self.entries), [0x0400, 0x0401, 0x0A67])

    def test_ysf_tag_with_settings_and_fallback(self):
        check, fallback = fnv_check("YSF-DB0MTZ"), fnv_check("FM-PLAIN")
        self.assertEqual(self.entries[0x0400], bytes([
            103, 0xFF, check & 0xFF, check >> 8, 0x04, 3, 0, fallback & 0xFF, fallback >> 8,
            12, 34, 0x01]))

    def test_stand_in_record_is_receive_only_dmr(self):
        r = self.channel(1)
        self.assertEqual(r[0x18], 1)
        self.assertEqual(r[0x33] & 0x04, 0x04)

    def test_own_frequencies_keep_the_record_and_bad_dgid_reads_zero(self):
        check = fnv_check("YSF-OWN")
        self.assertEqual(self.entries[0x0401],
                         bytes([103, 0xFF, check & 0xFF, check >> 8, 0x03, 0, 0, 0]))
        r = self.channel(2)
        self.assertEqual(r[0x18], 0)
        self.assertEqual(r[0x33] & 0x04, 0)

    def test_callsign_record(self):
        self.assertEqual(self.entries[0x0A67], b"Q0TEST\0\0\0\0")

    def test_accept_invalid_crc_and_unconverted_parts(self):
        self.assertEqual(self.channel(4)[0x2A], 0x20)
        self.assertEqual(self.channel(1)[0x2A], 0)
        self.assertEqual(self.codeplug.notes["mode_unknown"], 1)
        self.assertEqual(self.codeplug.notes["mode_systems"], 1)


if __name__ == "__main__":
    unittest.main()
