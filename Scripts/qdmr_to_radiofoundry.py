#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Convert a qDMR YAML codeplug to a RadioFoundry BIN codeplug image.

Usage:
    python qdmr_to_radiofoundry.py INPUT_YAML [OUTPUT_BIN]

The default output is INPUT_YAML with a .bin suffix. The image is the
open-firmware codeplug layout RadioFoundry reads and writes (0x120000 bytes,
EEPROM image at 0, flash image at 0x20000), as produced by RadioFoundry's own
"qdmr YAML to a RadioFoundry codeplug image" converter, starting from a blank
codeplug. Load it with the RadioFoundry Codeplug Editor or write it to the
radio with RadioFoundry's tools.

Converted: channels, DMR and DTMF contacts, RX group lists, zones, the
default radio ID and name, boot text and call hang times. From the
radioFoundry block: YSF channels (mode, transmit, DG-IDs, VW, fallback and
own frequencies), the YSF callsign and Accept Invalid CRC, written to the
codeplug settings area. Not converted: scan lists, APRS/positioning, roaming,
encryption, and the radioFoundry block's systems and other channel modes.
Channels whose frequency lies in the air band or broadcast FM band are made
receive-only. Anything shortened, cut or dropped is reported on stderr.
"""

# The qDMR mapping and the record encoders are ported from RadioFoundry
# (site/static/js/codeplug/{qdmr,model,records,fields,image}.js,
# https://github.com/RadioFoundry/RadioFoundry), which carries this notice:
#
#   Copyright (c) 2026 The RadioFoundry Authors
#
#   Permission is hereby granted, free of charge, to any person obtaining a
#   copy of this software and associated documentation files (the
#   "Software"), to deal in the Software without restriction, including
#   without limitation the rights to use, copy, modify, merge, publish,
#   distribute, sublicense, and/or sell copies of the Software, and to permit
#   persons to whom the Software is furnished to do so, subject to the
#   following conditions:
#
#   The above copyright notice and this permission notice shall be included
#   in all copies or substantial portions of the Software.
#
#   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
#   OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
#   MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN
#   NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
#   DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
#   OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE
#   USE OR OTHER DEALINGS IN THE SOFTWARE.

import argparse
import math
import re
import sys
import zlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError as exc:
    raise SystemExit(
        "PyYAML is required. Install it with: python -m pip install PyYAML"
    ) from exc


# --- Image layout (open-firmware-cps.md 7) ---

CODEPLUG_SPAN = 0x120000
EE = 0x00000
FL = 0x20000

LIMITS = {
    "channels": 1024, "zones": 68, "zoneChannels": 80, "contacts": 1024,
    "rxLists": 76, "rxListContacts": 32, "dtmfContacts": 63, "name": 16,
    "radioName": 8, "bootText": 16,
}

CH_SIZE = 56
CH_PER_BANK = 128
BANK0 = EE + 0x3780
BANK1 = FL + 0x7B1B0
BANK_STRIDE = 16 + CH_PER_BANK * CH_SIZE
GENERAL = EE + 0x00E0
DTMF_CONTACTS = EE + 0x2F88
BOOT_TEXT = EE + 0x7540
ZONE_BITMAP = EE + 0x8010
ZONE_DATA = EE + 0x8030
ZONE_RECORD = 0xB0
CONTACTS = FL + 0x87620
CONTACT_SIZE = 24
LIST_COUNTS = FL + 0x8D620
LISTS = FL + 0x8D6A0
LIST_SIZE = 80

# The codeplug settings area (RadioFoundry docs/spec/codeplug-settings.md): keyed values in one
# 4 KB EEPROM sector, here holding the channel modes (docs/spec/channel-modes.md)
KV_ADDR = EE + 0x0E000
KV_SIZE = 0x1000
KV_HDR = 16
KV_MAGIC = b"RFKV"
KV_VERSION = 1
MODE_KEY_TAG = 0x0400
MODE_KEY_SETTING = 0x0A00
TAG_TX, TAG_BASE_OWN, TAG_FALLBACK = 0x01, 0x02, 0x04
NO_SYSTEM = 0xFF
# YSF (docs/spec/ysf-codeplug.md): channel kind 103; params TX DG-ID, RX DG-ID, flags (bit 0 VW)
YSF_KIND = 103
YSF_DGID_MAX = 99
YSF_VW = 0x01
YSF_CALL_LEN = 10
YSF_CALL_RE = re.compile(r"^[0-9A-Z/-]{0,10}$")
# The modes the radioFoundry block may name, by short name and kind id; only YSF is converted
MODE_KINDS = {"T3": 1, "P25": 2, "P25T": 3, "NXDN": 4, "AES": 5, "YSF": YSF_KIND}

POWER = {"Min": 1, "Low": 3, "Mid": 6, "High": 9, "Max": 10}
ALIAS = ["None", "APRS", "Text", "Both"]
CALL_TYPES = ["group", "private", "all"]
CALL = {"GroupCall": "group", "PrivateCall": "private", "AllCall": "all"}
ALL_CALL_ID = 0xFFFFFF
DTMF = "0123456789ABCD*#"
AIR_HZ = (108_000_000, 137_000_000)
BCAST_HZ = (65_000_000, 108_000_000)

# Characters the radio's font draws at a byte of its own
TEXT_TO_BYTE = {"\u2026": 0x80, "\u2192": 0x82, "\u2912": 0x84, "\u2913": 0x85}

NOTE_TEXT = {
    "shortened": "names shortened to fit",
    "tot_off": "channels with timeout 0/infinite use the radio's TX timeout",
    "list_cut": "group lists cut to 32 contacts",
    "zone_cut": "zones cut to 80 channels",
    "contact_type": "contacts of an unsupported type dropped",
    "radio_id_type": "radio IDs of an unsupported type dropped",
    "channel_type": "channels of an unsupported type dropped",
    "bad_frequency": "channels with an unreadable frequency dropped",
    "bad_tone": "unreadable sub-tones ignored",
    "scan_lists": "scan lists are not part of the RadioFoundry codeplug",
    "roaming": "roaming is not converted",
    "encryption": "encryption keys are not converted",
    "positioning": "positioning/APRS systems are not converted",
    "mode_systems": "radioFoundry systems are not converted",
    "mode_unknown": "channel modes other than YSF are not converted",
    "mode_settings": "radio-wide settings of modes other than YSF are not converted",
    "mode_system_ref": "unknown radioFoundry system references ignored",
    "bad_callsign": "an invalid YSF callsign ignored",
    "listen_band": "air band/broadcast FM channels made receive-only",
}


# --- YAML (qDMR writes YAML 1.2: only true/false are booleans) ---

class Tag:
    """A tagged scalar such as `!default ""`."""

    def __init__(self, tag: str, value: Any) -> None:
        self.tag = tag
        self.value = value


class QdmrLoader(yaml.SafeLoader):
    pass


QdmrLoader.yaml_implicit_resolvers = {
    key: [(tag, rx) for tag, rx in resolvers
          if tag not in ("tag:yaml.org,2002:bool", "tag:yaml.org,2002:int")]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
QdmrLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"))
QdmrLoader.add_implicit_resolver(
    "tag:yaml.org,2002:int", re.compile(r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$"),
    list("-+0123456789"))


def _construct_int(loader: yaml.SafeLoader, node: yaml.Node) -> int:
    value = loader.construct_scalar(node)
    if value.startswith("0o"):
        return int(value[2:], 8)
    if value.startswith("0x"):
        return int(value[2:], 16)
    return int(value)


def _construct_tag(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Tag:
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node)
    else:
        value = loader.construct_mapping(node)
    return Tag("!" + suffix, value)


QdmrLoader.add_constructor("tag:yaml.org,2002:int", _construct_int)
QdmrLoader.add_multi_constructor("!", _construct_tag)


# --- Values ---

def _is_default(v: Any) -> bool:
    return isinstance(v, Tag) and v.tag == "!default"


def _untag(v: Any) -> Any:
    return v.value if isinstance(v, Tag) else v


def _text(v: Any) -> str:
    v = _untag(v)
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _number(v: Any) -> float:
    """JavaScript's Number(v) || 0."""
    v = _untag(v)
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else 0.0
    try:
        n = float(str(v).strip() or 0)
    except ValueError:
        return 0.0
    return n if math.isfinite(n) else 0.0


def _round(x: float) -> int:
    """JavaScript's Math.round: halves round up."""
    return math.floor(x + 0.5)


def _clamp(v: Any, lo: int, hi: int) -> int:
    v = _round(_number(v))
    return lo if v < lo else hi if v > hi else v


def parse_frequency(v: Any) -> int | None:
    """Hz on the 10 Hz grid from `439.5625 MHz`, `145 kHz` or a bare MHz number."""
    v = _untag(v)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return _round(v * 1e5) * 10 if v > 0 else None
    m = re.fullmatch(r"\s*([0-9]*\.?[0-9]+)\s*(GHz|MHz|kHz|Hz)?\s*", str(v or ""), re.I)
    if not m:
        return None
    scale = {"ghz": 1e9, "mhz": 1e6, "khz": 1e3, "hz": 1}[(m[2] or "MHz").lower()]
    hz = _round(float(m[1]) * scale / 10) * 10
    return hz if 0 < hz < 1e10 else None


def parse_duration(v: Any) -> float | None:
    """Milliseconds; 0 for off or infinite; None for !default or nothing."""
    if v is None or _is_default(v):
        return None
    v = _untag(v)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v * 1000
    s = str(v).strip()
    if re.fullmatch(r"(infinite|off|none|disabled?)", s, re.I):
        return 0
    m = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*(ms|s|sec|min|h)?", s, re.I)
    if not m:
        return None
    unit = {"ms": 1, "s": 1000, "sec": 1000, "min": 60000, "h": 3600000}
    return float(m[1]) * unit[(m[2] or "s").lower()]


def parse_tone(text: str) -> str | None:
    """Normalized tone (`88.5`, `D023N`, `D023I`, or ``), or None if not a tone."""
    s = str(text or "").strip().upper()
    if s in ("", "NONE", "OFF"):
        return ""
    m = re.fullmatch(r"D?([0-7]{1,3})([NI])", s) or re.fullmatch(r"D([0-7]{1,3})", s)
    if m:
        return "D" + m[1].zfill(3) + ((m.group(2) if m.re.groups > 1 else None) or "N")
    m = re.fullmatch(r"(\d{2,3})(?:\.(\d))?", s)
    if m:
        tenths = int(m[1]) * 10 + int(m[2] or 0)
        if 300 <= tenths <= 3000:
            return f"{tenths / 10:.1f}"
    return None


def parse_sub_tone(v: Any) -> str | None:
    v = _untag(v)
    if v is None or v == "":
        return ""
    if not isinstance(v, dict):
        return None
    if "ctcss" in v:
        m = re.match(r"\s*([-+]?[0-9]*\.?[0-9]+)", _text(v["ctcss"]))
        return parse_tone(f"{float(m[1]):.1f}" if m else "x")
    if "dcs" in v:
        m = re.fullmatch(r"([-+niNI])?0*([0-7]{1,3})", _text(v["dcs"]).strip())
        if not m:
            return None
        inverted = m[1] == "-" or (m[1] or "").lower() == "i"
        return "D" + m[2].zfill(3) + ("I" if inverted else "N")
    return None


def from_locator(loc: Any) -> tuple[float, float] | None:
    """The centre of a Maidenhead square as (lat, lon)."""
    s = _text(loc).strip().upper()
    if not re.fullmatch(r"[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2})?)?", s):
        return None
    lon = (ord(s[0]) - 65) * 20 - 180 + int(s[2]) * 2
    lat = (ord(s[1]) - 65) * 10 - 90 + int(s[3])
    w, h = 2.0, 1.0
    if len(s) >= 6:
        w, h = 2 / 24, 1 / 24
        lon += (ord(s[4]) - 65) * w
        lat += (ord(s[5]) - 65) * h
    if len(s) == 8:
        w, h = w / 10, h / 10
        lon += int(s[6]) * w
        lat += int(s[7]) * h
    return _round((lat + h / 2) * 10000) / 10000, _round((lon + w / 2) * 10000) / 10000


def listen_band(hz: int) -> bool:
    return AIR_HZ[0] <= hz < AIR_HZ[1] or BCAST_HZ[0] <= hz < BCAST_HZ[1]


# --- Field encoders ---

def to_bcd(v: int, digits: int) -> int:
    w = 0
    for i in range(digits):
        w += (v % 10) << (4 * i)
        v //= 10
    return w


def put16(b: bytearray, off: int, v: int) -> None:
    b[off] = v & 0xFF
    b[off + 1] = (v >> 8) & 0xFF


def put_freq(b: bytearray, off: int, hz: int) -> None:
    b[off:off + 4] = to_bcd(_round(hz / 10), 8).to_bytes(4, "little")


def put_bcd_id(b: bytearray, off: int, ident: int) -> None:
    b[off:off + 4] = to_bcd(ident, 8).to_bytes(4, "big")


def put_tone(b: bytearray, off: int, text: str) -> None:
    t = parse_tone(text) or ""
    w = 0xFFFF
    if t.startswith("D"):
        w = 0x8000 | (0x4000 if t.endswith("I") else 0)
        w |= (int(t[1]) << 8) | (int(t[2]) << 4) | int(t[3])
    elif t:
        w = to_bcd(_round(float(t) * 10), 4)
    put16(b, off, w)


def name_bytes(text: str) -> list[list[int]]:
    """Each character as the bytes the radio draws it with."""
    out = []
    for ch in str(text or ""):
        cp = ord(ch)
        if ch in TEXT_TO_BYTE:
            out.append([TEXT_TO_BYTE[ch]])
        elif cp in (0x81, 0x83) or 0x20 <= cp < 0x7F or 0xA0 <= cp < 0xFF:
            out.append([cp])
        elif 0x800 <= cp <= 0xFFFF:
            out.append([0xE0 | (cp >> 12), 0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F)])
        else:
            out.append([0x3F])
    return out


def put_name(b: bytearray, off: int, length: int, text: str) -> None:
    """The text, then 0xFF padding; a character is never cut in half."""
    b[off:off + length] = b"\xff" * length
    i = 0
    for chunk in name_bytes(text):
        if i + len(chunk) > length:
            break
        b[off + i:off + i + len(chunk)] = bytes(chunk)
        i += len(chunk)


def coord_bytes(x: float) -> tuple[int, int, int]:
    a = min(abs(x), 255.9999)
    deg = math.floor(a)
    frac = _round((a - deg) * 10000)
    if frac > 9999:
        deg, frac = deg + 1, 0
    v = (0x800000 if x < 0 else 0) | (deg << 15) | frac
    return (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF


# --- The model ---

@dataclass(eq=False)
class Contact:
    name: str
    ident: int
    type: str
    timeslot: int
    number: int | None = None


@dataclass(eq=False)
class DtmfContact:
    name: str
    code: str
    number: int | None = None


@dataclass(eq=False)
class RxList:
    name: str
    contacts: list[Contact]
    number: int | None = None


@dataclass(eq=False)
class Channel:
    name: str
    rx_hz: int
    tx_hz: int
    dmr: bool
    power: int = 0
    tot: int = 0
    rx_tone: str = ""
    tx_tone: str = ""
    wide: bool = False
    rx_only: bool = False
    all_skip: bool = False
    zone_skip: bool = False
    vox: bool = False
    squelch: int = 0
    color_code: int = 0
    timeslot: int = 1
    contact: Contact | None = None
    rx_list: RxList | None = None
    dmr_id: int = 0
    no_beep: bool = False
    no_eco: bool = False
    dmo: bool = False
    roam: bool = False
    alias_ts1: int = 0
    alias_ts2: int = 0
    location: tuple[float, float] | None = None
    accept_bad_crc: bool = False
    # channel mode (radioFoundry block): kind 0 is a plain channel
    kind: int = 0
    tag_tx: bool = False
    base_own: bool = False
    fallback: "Channel | None" = None
    tx_dgid: int = 0
    rx_dgid: int = 0
    tx_vw: bool = False
    number: int | None = None


@dataclass
class Zone:
    name: str
    channels: list[Channel]


@dataclass
class General:
    radio_name: str = ""
    dmr_id: int = 0
    boot_line1: str = ""
    boot_line2: str = ""
    group_hang: int | None = None
    private_hang: int | None = None
    ysf_callsign: str = ""


@dataclass
class Codeplug:
    channels: list[Channel] = field(default_factory=list)
    contacts: list[Contact] = field(default_factory=list)
    dtmf_contacts: list[DtmfContact] = field(default_factory=list)
    rx_lists: list[RxList] = field(default_factory=list)
    zones: list[Zone] = field(default_factory=list)
    general: General = field(default_factory=General)
    notes: Counter = field(default_factory=Counter)


def _element(x: Any) -> tuple[str, dict] | None:
    """The single entry of `{dmr: {...}}` and its type."""
    if not isinstance(x, dict) or len(x) != 1:
        return None
    kind, value = next(iter(x.items()))
    return (str(kind), value) if isinstance(value, dict) else None


def import_qdmr(doc: Any) -> Codeplug:
    if not isinstance(doc, dict) or not (
            doc.get("channels") or doc.get("contacts") or doc.get("radioIDs")):
        raise ValueError("this file is not a qDMR codeplug")
    cp = Codeplug()
    notes = cp.notes

    def section(key: str) -> list:
        value = doc.get(key)
        return value if isinstance(value, list) else []

    def sub(parent: Any, key: str) -> dict:
        value = parent.get(key) if isinstance(parent, dict) else None
        return value if isinstance(value, dict) else {}

    def shorten(s: Any, limit: int) -> str:
        s = _text(s)
        if len(s) <= limit:
            return s
        notes["shortened"] += 1
        return s[:limit]

    settings = sub(doc, "settings")

    ids: dict[str, tuple[str, int]] = {}
    for x in section("radioIDs"):
        e = _element(x)
        if e and e[0] in ("dmr", "digital"):
            ids[_text(e[1].get("id"))] = (_text(e[1].get("name")), int(_number(e[1].get("number"))))
        else:
            notes["radio_id_type"] += 1
    default_id = ids.get(_text(settings.get("defaultID"))) or next(iter(ids.values()), None)

    contact_by_id: dict[str, Contact] = {}
    for x in section("contacts"):
        e = _element(x)
        if not e:
            continue
        kind, v = e
        if kind in ("dmr", "digital"):
            call = CALL.get(_text(v.get("type")))
            if not call:
                notes["contact_type"] += 1
                continue
            override = _text(sub(v, "openGD77").get("timeSlotOverride"))
            c = Contact(
                shorten(v.get("name"), LIMITS["name"]),
                ALL_CALL_ID if call == "all" else int(_number(v.get("number"))),
                call, 1 if override == "TS1" else 2 if override == "TS2" else 0)
            cp.contacts.append(c)
            contact_by_id[_text(v.get("id"))] = c
        elif kind == "dtmf":
            cp.dtmf_contacts.append(DtmfContact(
                shorten(v.get("name"), LIMITS["name"]), _text(v.get("number")).upper()))
        else:
            notes["contact_type"] += 1

    list_by_id: dict[str, RxList] = {}
    for g in section("groupLists"):
        if not isinstance(g, dict):
            continue
        refs = g.get("contacts") if isinstance(g.get("contacts"), list) else []
        members = [contact_by_id[_text(r)] for r in refs if _text(r) in contact_by_id]
        if len(members) > LIMITS["rxListContacts"]:
            notes["list_cut"] += 1
        rx_list = RxList(shorten(g.get("name"), LIMITS["name"]), members[:LIMITS["rxListContacts"]])
        cp.rx_lists.append(rx_list)
        list_by_id[_text(g.get("id"))] = rx_list

    audio = sub(settings, "audio")

    def vox_on(v: Any) -> bool:
        if v is None or _is_default(v):
            av = audio.get("vox")
            return av is not None and _text(av) != "off" and _number(av) != 0
        v = _untag(v)
        if isinstance(v, bool):
            return v
        return isinstance(v, (int, float)) and v > 0

    channel_by_id: dict[str, Channel] = {}
    blocks: list[tuple[Channel, dict | None]] = []
    for x in section("channels"):
        e = _element(x)
        if not e:
            continue
        kind, v = e
        dmr = kind in ("dmr", "digital")
        if not dmr and kind not in ("fm", "analog"):
            notes["channel_type"] += 1
            continue
        rx_hz = parse_frequency(v.get("rxFrequency"))
        tx_hz = parse_frequency(v.get("txFrequency", v.get("rxFrequency")))
        if not rx_hz or not tx_hz:
            notes["bad_frequency"] += 1
            continue
        o = sub(v, "openGD77")
        tot = parse_duration(v.get("timeout"))
        if tot == 0:
            notes["tot_off"] += 1
        c = Channel(
            name=shorten(v.get("name"), LIMITS["name"]), rx_hz=rx_hz, tx_hz=tx_hz, dmr=dmr,
            power=POWER.get(_text(v.get("power")), 0),
            tot=min(math.ceil(tot / 15000) * 15, 255 * 15) if tot else 0,
            rx_only=v.get("rxOnly") is True, all_skip=o.get("scanAllSkip") is True,
            zone_skip=o.get("scanZoneSkip") is True, vox=vox_on(v.get("vox")),
            no_beep=o.get("beep") is False, no_eco=o.get("powerSave") is False,
            alias_ts1=max(0, ALIAS.index(t) if (t := _text(o.get("talkerAliasTS1"))) in ALIAS else 0),
            alias_ts2=max(0, ALIAS.index(t) if (t := _text(o.get("talkerAliasTS2"))) in ALIAS else 0),
            location=from_locator(o.get("location")))
        if v.get("scanList") is not None:
            notes["scan_lists"] += 1
        if dmr:
            c.color_code = min(max(int(_number(v.get("colorCode"))), 0), 15)
            c.timeslot = 2 if _text(v.get("timeSlot")) == "TS2" else 1
            c.contact = contact_by_id.get(_text(v.get("contact")))
            c.rx_list = list_by_id.get(_text(v.get("groupList")))
            radio_id = v.get("radioId", v.get("radioID"))
            if radio_id is not None and not _is_default(radio_id):
                found = ids.get(_text(radio_id))
                if found and found != default_id:
                    c.dmr_id = found[1]
            c.roam = v.get("roaming") is not None
            c.dmo = sub(v, "extended").get("talkaround") is True
        else:
            c.wide = _text(v.get("bandwidth")) == "Wide"
            for key, attr in (("rxTone", "rx_tone"), ("txTone", "tx_tone")):
                tone = parse_sub_tone(v.get(key))
                if tone is None:
                    notes["bad_tone"] += 1
                else:
                    setattr(c, attr, tone)
            sq = _untag(v.get("squelch"))
            if isinstance(sq, (int, float)) and not isinstance(sq, bool) and sq > 0:
                c.squelch = min(sq * 2, 21)
        # Nothing transmits in the air band or broadcast FM band (RadioFoundry followListen)
        if listen_band(c.rx_hz):
            if not c.rx_only or c.tx_hz != c.rx_hz:
                notes["listen_band"] += 1
            c.rx_only, c.tx_hz = True, c.rx_hz
        elif listen_band(c.tx_hz):
            if not c.rx_only:
                notes["listen_band"] += 1
            c.rx_only = True
        cp.channels.append(c)
        channel_by_id[_text(v.get("id"))] = c
        block = v.get("radioFoundry")
        blocks.append((c, block if isinstance(block, dict) else None))

    # A zone with A and B lists becomes two zones, "<name> A" and "<name> B"
    for z in section("zones"):
        if not isinstance(z, dict):
            continue

        def pick(key: str) -> list[Channel]:
            refs = z.get(key) if isinstance(z.get(key), list) else []
            return [channel_by_id[_text(r)] for r in refs if _text(r) in channel_by_id]

        a, b, name = pick("A"), pick("B"), _text(z.get("name"))
        if b:
            cp.zones.append(Zone(shorten(f"{name} A", LIMITS["name"]), a))
            cp.zones.append(Zone(shorten(f"{name} B", LIMITS["name"]), b))
        else:
            cp.zones.append(Zone(shorten(name, LIMITS["name"]), a))
    for z in cp.zones:
        if len(z.channels) > LIMITS["zoneChannels"]:
            notes["zone_cut"] += 1
            z.channels = z.channels[:LIMITS["zoneChannels"]]

    scan_lists = doc.get("scanLists")
    if isinstance(scan_lists, list) and scan_lists:
        notes["scan_lists"] += 1
    roaming = doc.get("roaming")
    if roaming and (not isinstance(roaming, dict) or any(roaming.values())):
        notes["roaming"] += 1
    if sub(doc, "commercial").get("encryptionKeys"):
        notes["encryption"] += 1
    if section("positioning"):
        notes["positioning"] += len(section("positioning"))

    tables = (("channels", cp.channels), ("contacts", cp.contacts), ("rxLists", cp.rx_lists),
              ("dtmfContacts", cp.dtmf_contacts), ("zones", cp.zones))
    for key, rows in tables:
        if len(rows) > LIMITS[key]:
            notes["too_many_" + key] += len(rows) - LIMITS[key]
        if key != "zones":
            for i, row in enumerate(rows):
                row.number = i + 1 if i < LIMITS[key] else None
    import_modes(cp, doc.get("radioFoundry"), blocks, channel_by_id)

    g = cp.general
    if default_id:
        g.dmr_id = default_id[1]
        g.radio_name = shorten(default_id[0], LIMITS["radioName"])
    boot = sub(settings, "boot")
    if boot.get("message1") is not None:
        g.boot_line1 = shorten(boot["message1"], LIMITS["bootText"])
    if boot.get("message2") is not None:
        g.boot_line2 = shorten(boot["message2"], LIMITS["bootText"])
    dmr_settings = sub(settings, "dmr")
    for key, attr in (("groupCallHangTime", "group_hang"), ("privateCallHangTime", "private_hang")):
        ms = parse_duration(dmr_settings.get(key))
        if ms is not None:
            setattr(g, attr, min(_round(ms / 500), 255))
    return cp


def _mode_int(v: Any, default: int) -> int:
    """A mode setting read as a number (RadioFoundry fieldsIn): the default when unreadable."""
    v = _untag(v)
    if v is None or isinstance(v, bool) or v == "":
        return default
    try:
        n = float(v)
    except (TypeError, ValueError):
        return default
    return int(n) if math.isfinite(n) and n == int(n) else default


def _dgid(v: Any) -> int:
    n = _mode_int(v, 0)
    return n if 0 <= n <= YSF_DGID_MAX else 0


def import_modes(cp: Codeplug, top: Any, blocks: list[tuple[Channel, dict | None]],
                 channel_by_id: dict[str, Channel]) -> None:
    """The radioFoundry block (RadioFoundry qdmrmodes.js importModes): channel modes and the
    modes' radio-wide settings, after every channel has its number. Only YSF is converted."""
    notes = cp.notes
    for c, b in blocks:
        if b and b.get("acceptInvalidCrc") is True:
            c.accept_bad_crc = c.dmr
    if not isinstance(top, dict) and not any(b for _, b in blocks):
        return

    if isinstance(top, dict):
        systems = top.get("systems")
        if isinstance(systems, list) and systems:
            notes["mode_systems"] += len(systems)
        mode_settings = top.get("modeSettings")
        for kind, values in (mode_settings.items() if isinstance(mode_settings, dict) else ()):
            if _text(kind) != "YSF":
                notes["mode_settings"] += 1
                continue
            call = _untag(values.get("callsign")) if isinstance(values, dict) else None
            call = "" if call is None else str(call).strip().upper()
            if YSF_CALL_RE.match(call):
                cp.general.ysf_callsign = call
            else:
                notes["bad_callsign"] += 1

    for c, b in blocks:
        if not b or b.get("mode") is None:
            continue
        mode = _untag(b.get("mode"))
        kind = MODE_KINDS.get(_text(mode), mode if mode in MODE_KINDS.values() else None)
        if kind != YSF_KIND:
            notes["mode_unknown"] += 1
            continue
        if b.get("system") is not None:
            notes["mode_system_ref"] += 1
        tx = b.get("transmit")
        settings = b.get("settings") if isinstance(b.get("settings"), dict) else {}
        c.kind = YSF_KIND
        c.tag_tx = True if tx is None else _untag(tx) is True
        c.base_own = b.get("ownFrequencies") is True
        fallback = b.get("fallback")
        c.fallback = None if fallback is None else channel_by_id.get(_text(fallback))
        c.tx_dgid = _dgid(settings.get("txDgid"))
        c.rx_dgid = _dgid(settings.get("rxDgid"))
        c.tx_vw = _untag(settings.get("txVw")) is True
        # The record is the safe stand-in (channel-modes.md 2.3): DMR, receive only, unless the
        # channel's own frequencies stand on their own
        if not c.base_own:
            c.dmr, c.rx_only = True, True


# --- Encoding onto a blank image ---

def blank_image() -> bytearray:
    """Erased flash with the in-use bitmaps, zone table and list counts cleared."""
    b = bytearray(b"\xff" * CODEPLUG_SPAN)
    b[BANK0:BANK0 + 16] = bytes(16)
    for bank in range(1, 8):
        a = BANK1 + (bank - 1) * BANK_STRIDE
        b[a:a + 16] = bytes(16)
    b[ZONE_BITMAP:ZONE_DATA + LIMITS["zones"] * ZONE_RECORD] = bytes(
        ZONE_DATA + LIMITS["zones"] * ZONE_RECORD - ZONE_BITMAP)
    b[LIST_COUNTS:LIST_COUNTS + LIMITS["rxLists"]] = bytes(LIMITS["rxLists"])
    return b


def bank_bitmap(bank: int) -> int:
    return BANK0 if bank == 0 else BANK1 + (bank - 1) * BANK_STRIDE


def channel_addr(n: int) -> int:
    return bank_bitmap((n - 1) // CH_PER_BANK) + 16 + ((n - 1) % CH_PER_BANK) * CH_SIZE


def _ref(x: Any) -> int:
    return x.number or 0 if x is not None else 0


def encode_channel(c: Channel) -> bytearray:
    r = bytearray(CH_SIZE)
    put_name(r, 0, 16, c.name)
    put_freq(r, 0x10, c.rx_hz)
    put_freq(r, 0x14, c.tx_hz)
    r[0x18] = 1 if c.dmr else 0
    r[0x19] = _clamp(c.power, 0, 255)
    r[0x1B] = _clamp(math.ceil(c.tot / 15), 0, 255)
    put_tone(r, 0x20, c.rx_tone)
    put_tone(r, 0x22, c.tx_tone)
    r[0x33] = ((0x02 if c.wide else 0) | (0x04 if c.rx_only else 0) | (0x10 if c.all_skip else 0)
               | (0x20 if c.zone_skip else 0) | (0x40 if c.vox else 0))
    r[0x37] = _clamp(c.squelch, 0, 21)
    r[0x2C] = c.color_code & 0x0F
    r[0x31] = 0x40 if c.timeslot == 2 else 0
    put16(r, 0x2E, _ref(c.contact))
    r[0x2B] = _clamp(_ref(c.rx_list), 0, 255)
    r[0x26] = ((0x80 if c.dmr_id else 0) | (0x40 if c.no_beep else 0) | (0x20 if c.no_eco else 0)
               | (0x08 if c.location else 0) | (0x04 if c.dmo else 0) | (0x01 if c.roam else 0))
    if c.dmr_id:
        r[0x27:0x2A] = (c.dmr_id & 0xFFFFFF).to_bytes(3, "big")
    else:
        r[0x27:0x2A] = b"\x00\x16\x00"
    r[0x30] = (c.alias_ts1 & 3) | ((c.alias_ts2 & 3) << 2)
    r[0x2A] = 0x20 if c.accept_bad_crc else 0
    if c.location and (abs(c.location[0]) > 0.00005 or abs(c.location[1]) > 0.00005):
        r[0x1D], r[0x1C], r[0x1A] = coord_bytes(c.location[0])
        r[0x24], r[0x1F], r[0x1E] = coord_bytes(c.location[1])
    return r


def name_check(name: str) -> int:
    """FNV-1a 32 over the name as a channel record stores it (16 octets; 0x00 from the first
    0x00 or 0xFF on), the halves XORed (channel-modes.md 2.2)."""
    r = bytearray(16)
    put_name(r, 0, 16, name)
    h, end = 0x811C9DC5, False
    for x in r:
        end = end or x in (0x00, 0xFF)
        h = ((h ^ (0 if end else x)) * 0x01000193) & 0xFFFFFFFF
    return (h ^ (h >> 16)) & 0xFFFF


def encode_tag(c: Channel) -> bytes:
    """A YSF channel's tag (channel-modes.md 2.1): kind, system, name check, flags, the
    fallback's number and check when there is one, then the kind's params."""
    fb = c.fallback.number if c.fallback is not None and c.fallback.number else 0
    flags = (TAG_TX if c.tag_tx else 0) | (TAG_BASE_OWN if c.base_own else 0) | (TAG_FALLBACK if fb else 0)
    v = bytearray([c.kind, NO_SYSTEM, 0, 0, flags])
    put16(v, 2, name_check(c.name))
    if fb:
        v += bytes(4)
        put16(v, 5, fb)
        put16(v, 7, name_check(c.fallback.name))
    v += bytes([c.tx_dgid, c.rx_dgid, YSF_VW if c.tx_vw else 0])
    return bytes(v)


def encode_area(entries: list[tuple[int, bytes]]) -> bytes:
    """The settings area's sector: header, the entries, 0xFF to the end (codeplug-settings.md)."""
    data = b"".join(key.to_bytes(2, "little") + len(v).to_bytes(2, "little") + v for key, v in entries)
    if KV_HDR + len(data) > KV_SIZE:
        raise ValueError("the channel modes do not fit the codeplug settings area")
    s = bytearray(b"\xff" * KV_SIZE)
    s[0:4] = KV_MAGIC
    s[4] = KV_VERSION
    s[5] = KV_HDR
    s[6:8] = len(data).to_bytes(2, "little")
    s[8:12] = zlib.crc32(data).to_bytes(4, "little")
    s[12:KV_HDR] = bytes(KV_HDR - 12)
    s[KV_HDR:KV_HDR + len(data)] = data
    return bytes(s)


def mode_entries(cp: Codeplug) -> list[tuple[int, bytes]]:
    """The settings area's entries: a tag for each YSF channel at its number, in channel order,
    then the YSF callsign record when one is set."""
    out = [(MODE_KEY_TAG + c.number - 1, encode_tag(c)) for c in cp.channels if c.kind and c.number]
    call = cp.general.ysf_callsign
    if call:
        out.append((MODE_KEY_SETTING + YSF_KIND, call.encode("ascii").ljust(YSF_CALL_LEN, b"\0")))
    return out


def encode(cp: Codeplug) -> bytearray:
    b = blank_image()

    bits = bytearray(LIMITS["channels"] // 8)
    for c in cp.channels:
        if not c.number:
            continue
        bits[(c.number - 1) >> 3] |= 1 << ((c.number - 1) & 7)
        a = channel_addr(c.number)
        b[a:a + CH_SIZE] = encode_channel(c)
    for bank in range(8):
        b[bank_bitmap(bank):bank_bitmap(bank) + 16] = bits[bank * 16:bank * 16 + 16]

    zones = cp.zones[:LIMITS["zones"]]
    for slot, z in enumerate(zones):
        r = bytearray(ZONE_RECORD)
        put_name(r, 0, 16, z.name)
        for i, n in enumerate([n for n in map(_ref, z.channels) if n][:80]):
            put16(r, 16 + 2 * i, n)
        b[ZONE_DATA + slot * ZONE_RECORD:ZONE_DATA + (slot + 1) * ZONE_RECORD] = r
        b[ZONE_BITMAP + (slot >> 3)] |= 1 << (slot & 7)

    for c in cp.contacts:
        if not c.number:
            continue
        a = CONTACTS + (c.number - 1) * CONTACT_SIZE
        r = bytearray(b[a:a + CONTACT_SIZE])
        put_name(r, 0, 16, c.name)
        put_bcd_id(r, 0x10, ALL_CALL_ID if c.type == "all" else c.ident)
        r[0x14] = CALL_TYPES.index(c.type)
        r[0x15] = r[0x16] = 0
        r[0x17] = (c.timeslot - 1) << 1 if c.timeslot else 0x01
        b[a:a + CONTACT_SIZE] = r

    for rx_list in cp.rx_lists:
        if not rx_list.number:
            continue
        members = [n for n in map(_ref, rx_list.contacts) if n][:32]
        r = bytearray(LIST_SIZE)
        put_name(r, 0, 16, rx_list.name)
        for i, n in enumerate(members):
            put16(r, 16 + 2 * i, n)
        a = LISTS + (rx_list.number - 1) * LIST_SIZE
        b[a:a + LIST_SIZE] = r
        b[LIST_COUNTS + rx_list.number - 1] = len(members) + 1

    for d in cp.dtmf_contacts:
        if not d.number:
            continue
        r = bytearray(b"\xff" * 32)
        put_name(r, 0, 16, d.name)
        codes = [DTMF.index(ch) for ch in d.code.upper() if ch in DTMF][:16]
        r[16:16 + len(codes)] = bytes(codes)
        a = DTMF_CONTACTS + (d.number - 1) * 32
        b[a:a + 32] = r

    g = cp.general
    if g.radio_name:
        put_name(b, GENERAL, 8, g.radio_name)
    if g.dmr_id:
        put_bcd_id(b, GENERAL + 8, g.dmr_id)
    if g.group_hang:
        b[GENERAL + 0x18] = g.group_hang
    if g.private_hang:
        b[GENERAL + 0x19] = g.private_hang
    if g.boot_line1:
        put_name(b, BOOT_TEXT, 16, g.boot_line1)
    if g.boot_line2:
        put_name(b, BOOT_TEXT + 16, 16, g.boot_line2)
    # the modes after the records they name (channel-modes.md 2.4); no area when there are none
    entries = mode_entries(cp)
    if entries:
        b[KV_ADDR:KV_ADDR + KV_SIZE] = encode_area(entries)
    return b


# --- Command line ---

def convert(source: Path, target: Path) -> Codeplug:
    try:
        doc = yaml.load(source.read_text(encoding="utf-8"), Loader=QdmrLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"{source}: not valid YAML: {exc}") from exc
    try:
        cp = import_qdmr(doc)
    except ValueError as exc:
        raise ValueError(f"{source}: {exc}") from exc
    target.write_bytes(encode(cp))
    return cp


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Convert a qDMR YAML codeplug to a RadioFoundry BIN codeplug image.")
    parser.add_argument("input", type=Path, help="qDMR YAML file")
    parser.add_argument("output", type=Path, nargs="?", help="output .bin (default: INPUT.bin)")
    args = parser.parse_args(argv)

    target = args.output or args.input.with_suffix(".bin")
    try:
        cp = convert(args.input, target)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    def stored(rows: list) -> int:
        return sum(1 for r in rows if r.number)

    print(f"Wrote {target} ({CODEPLUG_SPAN} bytes): {stored(cp.channels)} channels, "
          f"{min(len(cp.zones), LIMITS['zones'])} zones, {stored(cp.contacts)} contacts, "
          f"{stored(cp.rx_lists)} group lists, {stored(cp.dtmf_contacts)} DTMF contacts")
    for code, n in cp.notes.items():
        if code.startswith("too_many_"):
            text = f"{code[9:]} over the radio's limit dropped"
        else:
            text = NOTE_TEXT.get(code, code)
        print(f"note: {text} ({n})", file=sys.stderr)
    if not cp.general.dmr_id and any(c.dmr for c in cp.channels):
        print("note: no radio ID in the file; set the DMR ID on the radio before transmitting",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
