# Radio Channels

This repository contains QDMR-compatible YAML channel definitions, the same
channel lists as AnyTone AT-D890UV CPS CSV files and WaveX DM-32 channel
manager JSON files, and
Python utilities to merge them and to convert a YAML codeplug to a
RadioFoundry codeplug image.

## Channel files

The `qDMR-Channels/` directory contains channel lists organized by use,
including PMR446, Freenet, marine and aircraft channels, and IARU Region 1
amateur-radio channels. Files may define settings, channels, DMR contacts,
group lists, and zones. YAML comments in these files provide context for
specific channel plans and operating restrictions.

The `AnyTone-Channels/` directory holds the same lists, numbered like the
YAML files, as CSV files for the AnyTone AT-D890UV CPS:

- Most lists are a set of three files: `NN - NAME-Channel.CSV`,
  `NN - NAME-DMRZone.CSV` (one zone with all the list's channels) and
  `NN - NAME-ScanList.CSV` (scan lists of up to 50 channels; longer lists are
  split into `-A` and `-B` scan lists).
- The aircraft lists (`07 - AIR-INTL.CSV`, `08 - STR-AIRPORT.CSV`) use the
  CPS's AM Air format, and the Stuttgart broadcast list
  (`09 - FM-STUTTGART.CSV`) uses its FM radio format.

Channel names fit the radio's 16-character limit and match the YAML files.
Channels that are receive-only in the YAML files, such as the marine channels,
have `PTT Prohibit` set; the AM Air and FM radio lists are receive-only by
design. The YAML power levels map to the CPS as Min and Low to `Low`, Mid to
`Mid`, and High and Max to `High`. CTCSS/DCS tones are set on the Stuttgart FM
repeaters, with `CTCSS/DCS` squelch where a receive tone is used. DMR talk
groups and receive group lists are not part of these files; create them in the
CPS before importing digital channels. The digital channels use the
`DMR-Simplex` (99) and `Stuttgart` (26270) talk groups and the `DMR-SIMPLEX`
and `Stuttgart DMR` receive group lists. The CSV files have not yet been
tested in the CPS.

Always check the applicable national and local band plans and licensing
requirements before programming or transmitting. A channel definition is not
authorization to transmit.

## WaveX channels

`WaveX-Channels/` holds the lists as WaveX DM-32 channel manager files
(`"format": "wavex-dm32-channel-manager"`, version 1, as saved by WaveX 1.5).
Each file contains one zone, named after the list, and that zone's channel
records. The other sections (identity, memories, receive talk group lists,
talk group names, repeaters, satellites and settings) are empty. Where the
file has a `known` flag (`memKnown` and `identity.known`), it is set to
false. These files have not yet been loaded into the channel manager.

Channel records follow the firmware's channel layout. `rx` and `tx` are
in hertz, and `tx` 0 means receive only. `mode` is 0 FM, 1 DMR, 5 dPMR or
6 YSF. `wide` is true for the 25 kHz channels (the APRS channels and some
Stuttgart FM repeaters) and false for narrow ones. `rxTone` and `txTone` are
0: the CTCSS/DCS tones of the Stuttgart FM repeaters (WaveX file 18) are in the
qDMR and AnyTone files but not here, because the channel manager's tone
encoding is not documented. Set them in the channel manager before using
those repeaters. DMR channels set `tg`, `cc`, `ts` and group
call; other modes keep `cc` 1, `ts` 1, `tg` 0 and group call as placeholder
values. `power` is 1, `sq` 0 (the radio's squelch), `rxg` 0 (no receive talk
group list) and `skip` false. Frequencies keep their exact hertz value, so the
6.25 kHz digital Freenet channels are not rounded.

`WaveX-Channels/01 - pmr446.json` converts the 16 narrow-FM PMR446 channels.
It cannot carry the source's timeout, VOX or admit settings. Importing it does
not make a radio compliant with PMR446 rules: license-free PMR446 transmission
requires compliant equipment, including an integral antenna and a maximum
0.5 W ERP. The DM-32UV has a removable antenna and is not suitable for
license-free PMR446 transmission. WaveX also restricts transmission to
permitted bands by default.

`WaveX-Channels/02 - dmr446.json` converts the source's 16 DMR channels,
including group call 99, colour code 1 and time slot 1. It does not include
the source's receive group list or group-call matching. The PMR446 equipment
restrictions above also apply to digital PMR446; verify the source frequencies
and permitted use locally.

The other WaveX files numbered 03-06 and 07-19 convert qDMR lists 03-06
and 10-22; files 03-06 keep the qDMR numbers, and files 07-19 are three
lower than the qDMR numbers.
Receive-only channels use `tx` 0; their original TX frequencies remain in the
YAML. DMR channels retain their transmit contact, colour code and time slot,
but not receive group lists or group-call matching. Hardware tuning accuracy
at the six-decimal digital Freenet (04) frequencies has not been verified.
The APRS list supplies frequencies only, not APRS configuration. Check equipment
requirements and permitted use for Freenet, LPD and marine channels before
operating.

qDMR lists 07 and 08 (airband AM) and 09 (broadcast wide FM) have no WaveX
file here.

`WaveX-Channels/20 - stuttgart_ysf_repeaters_50km.json` contains the listed
Yaesu System Fusion repeaters within 50 km of Stuttgart centre (48.7758 N,
9.1829 E), using great-circle distances to the published repeater coordinates.
The six channels cover DB0MTZ (27.6 km), DB0GK (28.4 km), DB0TEK (29.6 km),
DB0BAC (39.8 km, two bands), and DB0ROB (39.9 km). Data was checked on
10 December 2026 against [repeatermap.de](https://repeatermap.de/) and
[afu.tools](https://afu.tools/relais/baden-wuerttemberg); repeater availability
and access settings can change. These channels are YSF, not DMR, and require
YSF-capable firmware and the voice codec. Check the frequencies and any DG-ID
requirements with the repeater operator before use.

Before loading a file into the [WaveX channel manager](https://wavexradio.com/dm32/zones)
and sending it to the radio, save the radio's current contents. Each file
holds only one zone, and sending can replace the zones, channels and other
data already on the radio.

## RadioFoundry channels

`RadioFoundry-Channels/` holds the DM-32UV qDMR codeplug of 16 December 2026,
split into one qDMR file per zone. The 22 files are numbered in the
codeplug's zone order, from `01 - pmr446.yaml` to `22 - hotspots.yaml`, and
each file is named after its zone.

Each file holds one zone, that zone's channels, and the DMR contacts and
receive group lists those channels use. Channels are copied as qdmr wrote
them, so the files use qdmr's own syntax: frequencies with units
(`446.00625 MHz`), `!default` values, `vox: off`, and the `openGD77`,
`extended` and `radioFoundry` channel settings. Contact and channel IDs come
from the codeplug and are unique across the files. The channel APRS
references, the APRS positioning systems, the radio ID and the radio settings
(boot text and default ID) are not included.

The zones differ from the lists in `qDMR-Channels/` in a few ways:

- The VHF and UHF simplex channels share one zone each for FM
  (`10 - fm-simplex.yaml`) and DMR (`11 - dmr-simplex.yaml`).
- `21 - str-ysf-repts.yaml` holds the six Stuttgart YSF repeaters. qdmr has
  no YSF channel type, so they are receive-only DMR channels whose
  `radioFoundry` block sets YSF mode, transmit, and the DG-ID and VW
  settings.
- `22 - hotspots.yaml` holds one YSF hotspot channel, set up the same way.

To combine the files into one codeplug and convert it to a RadioFoundry image:

```sh
python Scripts/merge_qdmr_yaml.py RadioFoundry-Channels
python Scripts/qdmr_to_radiofoundry.py RadioFoundry-Channels/combined_qdmr.yaml
```

The merger keeps the `!default` values, `vox: off` and the channels'
`radioFoundry` blocks. The converter turns each YSF channel into its YSF
mode, with transmit and DG-ID settings. The merged files hold no radio ID,
so set the DMR ID on the radio before transmitting.

## Merge the channel files

The merger requires Python 3 and PyYAML:

```sh
python -m pip install PyYAML
python Scripts/merge_qdmr_yaml.py qDMR-Channels
```

By default, the combined file is written to
`qDMR-Channels/combined_qdmr.yaml`. To choose another destination, pass it as
the second argument:

```sh
python Scripts/merge_qdmr_yaml.py qDMR-Channels Scripts/merged.yaml
```

To merge only selected files, pass them to `--files`. They are merged in the
order provided; the default output is `combined_qdmr.yaml` beside the first
selected file. Use `--output` to choose another destination:

```sh
python Scripts/merge_qdmr_yaml.py --files \
  "qDMR-Channels/01 - pmr446.yaml" \
  "qDMR-Channels/02 - dmr446.yaml" \
  --output Scripts/selected.yaml
```

In directory mode, the utility sorts input files by name; selected-file mode
uses the order provided. Both modes combine channel and zone entries, rename
colliding IDs and update their references. Identical DMR contacts and group
lists are deduplicated; conflicting same-name definitions or settings are
reported as errors. RadioFoundry's `radioFoundry` blocks are kept: a
channel's fallback channel and system follow renamed IDs, the top-level
blocks' systems are combined with unique IDs, and their mode settings (such
as the YSF callsign) must agree. The output file is excluded from subsequent directory
scans, so rerunning the command does not merge the previous output back in.

## Merge the AnyTone CSV files

`Scripts/merge_anytone_csv.py` combines AnyTone CPS CSV sets for import. Each
set uses one prefix: `NAME-Channel.CSV`, with optional `NAME-DMRZone.CSV` and
`NAME-ScanList.CSV`. Any other `.CSV` file with the CPS header of a broadcast
FM or airband (AM Air) list is merged into that list, whatever its name; these
files do not need a channel file. It requires only Python 3:

```sh
python Scripts/merge_anytone_csv.py AnyTone-Channels
```

The script writes `Channel.CSV`, `DMRZone.CSV`, `ScanList.CSV`, `FM.CSV` and
`AMAir.CSV` to the input directory, or to a second argument if provided. It
only writes the types it finds. Files are merged in alphabetical filename
order, ignoring case, and rows are renumbered. Rerunning the command ignores
the previous output files.

Channel, zone and scan-list names must be unique across all files. The script
rejects zone or scan-list members that are missing from the channel list or
have different frequencies. It also rejects channels that reference an unknown
scan list, and scan lists with more than 50 channels, the radio's limit. Talk
groups and receive group lists are not merged; create them in the CPS before
importing digital channels.

FM and airband names must also be unique. The radio holds up to 100 FM stations
and 256 airband channels. Each merged list keeps the VFO row (No. 101 for FM,
257 for airband) from its first input file.

In the CPS, import `Channel.CSV` first, then `DMRZone.CSV` and `ScanList.CSV`.
Import `FM.CSV` and `AMAir.CSV` into the FM and AM Air lists.

## Merge the WaveX JSON files

`Scripts/merge_wavex_json.py` combines WaveX DM-32 channel manager JSON files
into a single JSON file. It requires only Python 3:

```sh
python Scripts/merge_wavex_json.py WaveX-Channels
```

By default, the combined file is written to
`WaveX-Channels/combined_wavex.json`; pass a second argument or `--output` to
choose another destination. As with the qDMR merger, `--files` merges only the
listed files, in the order given:

```sh
python Scripts/merge_wavex_json.py --files \
  "WaveX-Channels/01 - pmr446.json" \
  "WaveX-Channels/02 - dmr446.json" \
  --output Scripts/selected.json
```

In directory mode, files are merged in alphabetical filename order, ignoring
case. Channel records are appended in that order, and each file's zones are
kept with their member indices moved to the merged record list, so the
merged file has one zone per list. Rerunning the command ignores the previous
output file. Every input must be a version 1 WaveX channel manager file;
other JSON files are rejected rather than mixed in.

Zone names must be unique across the files. Receive talk group list slots,
identity and settings are combined: an empty slot or an unknown identity gives
way to a filled one, and conflicting values are reported as errors. Contacts,
talk group names, repeaters and satellites are appended, skipping exact
duplicates. Files with memories are rejected. The `saved` date is the latest
one among the inputs. The script rejects more than 4,000 channels, the
radio's limit.

## Convert to a RadioFoundry codeplug

`Scripts/qdmr_to_radiofoundry.py` converts one qDMR YAML file, such as a
merged `combined_qdmr.yaml`, into a RadioFoundry BIN codeplug image. It
requires Python 3 and PyYAML, but not qdmr:

```sh
python Scripts/qdmr_to_radiofoundry.py qDMR-Channels/combined_qdmr.yaml
```

The image is written beside the input with a `.bin` suffix, or to a second
argument if provided. It is the 1,179,648-byte (0x120000) open-firmware layout
that RadioFoundry's Codeplug Editor opens and writes to the radio. The output
matches RadioFoundry's own "qdmr YAML to a RadioFoundry codeplug" converter
byte for byte, starting from a blank codeplug.

The script converts channels, DMR and DTMF contacts, receive group lists and
zones. It also converts the default radio ID and name, the boot text and the
call hang times. A zone with A and B lists becomes two zones. Scan lists, APRS
positioning and roaming are not part of this codeplug and are dropped.

From RadioFoundry's `radioFoundry` blocks, the script converts YSF channels
and Accept Invalid CRC. A channel's block sets YSF mode, whether it transmits
(`transmit`, default true), its TX and RX DG-IDs (0-99), DN or VW voice
(`txVw`), a fallback channel and `ownFrequencies`. Without `ownFrequencies`,
the channel record is a receive-only DMR stand-in, as RadioFoundry stores it.
The top-level block's YSF callsign (`modeSettings: {YSF: {callsign: ...}}`)
is converted too. These go to the codeplug settings area (0xE000), which
stays erased when a file has none. The block's systems and other channel
modes (T3, P25, NXDN, AES) are not converted and are reported. The YSF
encoding follows RadioFoundry's published codeplug source; it has not been
compared byte for byte with RadioFoundry's own converter.
Channels in the air band (108-137 MHz) or broadcast FM band (65-108 MHz) are
made receive-only. Names are cut to 16 characters, and zones to 80 channels;
the radio holds up to 1024 channels, 68 zones, 1024 contacts and 76 group
lists. The script reports anything it shortened or dropped. If the file has
no radio ID, set the DMR ID on the radio before transmitting.

## Run the tests

The tests are in `Scripts/tests/`. Run them from the repository root:

```sh
python -m unittest discover -s Scripts/tests -t Scripts -v
```

or from `Scripts/` with `python -m unittest -v`.

## License

This project is licensed under the GNU General Public License, version 3
(GPL-3.0-only). See the [official license text](https://www.gnu.org/licenses/gpl-3.0.html).
