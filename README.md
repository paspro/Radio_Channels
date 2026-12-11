# Radio Channels

This repository contains QDMR-compatible YAML channel definitions, the same
channel lists as AnyTone AT-D890UV CPS CSV files and WaveX CSV files, and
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

The CSV files follow the radio's 16-character name limit, so a few names are
shorter than in the YAML files. Channels that are receive-only in the YAML
files, such as the marine channels, have `PTT Prohibit` set; the AM Air and FM
radio lists are receive-only by design. DMR talk groups and receive
group lists are not part of these files; create them in the CPS before
importing digital channels. The CSV files have not yet been tested in the CPS.

Always check the applicable national and local band plans and licensing
requirements before programming or transmitting. A channel definition is not
authorization to transmit.

## WaveX channels

`WaveX-Channels/01 - pmr446.csv` converts the 16 narrow-FM PMR446 channels.
The CSV preserves the source frequencies but cannot carry its power, timeout,
VOX or admit settings. Importing it does not make a radio compliant with
PMR446 rules: license-free PMR446 transmission requires compliant equipment,
including an integral antenna and a maximum 0.5 W ERP. The DM-32UV has a
removable antenna and is not suitable for license-free PMR446 transmission.
WaveX also restricts transmission to permitted bands by default.

`WaveX-Channels/02 - dmr446.csv` converts the source's 16 DMR channels,
including group call 99, colour code 1 and time slot 1. The CSV cannot carry
the source's receive group list, group-call matching, power, timeout, VOX or
admit settings. The PMR446 equipment restrictions above also apply to digital
PMR446; verify the source frequencies and permitted use locally.

`WaveX-Channels/03 - dpmr446.csv` lists the 32 European dPMR446 channels,
which are spaced 6.25 kHz apart from 446.003125 to 446.196875 MHz across the
446.0-446.2 MHz band (ECC/DEC/(15)05). It has no qDMR or AnyTone equivalent.
WaveX supports dPMR on the DM-32 for receiving only, so every channel uses TX
frequency `0`. The CC, TS and Call fields hold placeholder values; the CSV
cannot set a dPMR colour code. The WaveX documentation does not say whether the
importer accepts the `dPMR` mode value or keeps six-decimal frequencies. After
importing, check both, and restore the RX values as described for digital
Freenet (05) if needed.

The other WaveX CSV files numbered 04-07 and 11-23 convert qDMR lists 03-06
and 10-22; WaveX numbers from 04 onward are one higher than the qDMR numbers.
Receive-only channels use TX frequency `0`; their original TX frequencies
remain in the YAML. DMR channels retain their transmit contact,
colour code and time slot, but not receive group lists or group-call matching.
Power, timeout, VOX and admit settings are not carried by these CSV files.
For digital Freenet (05), the WaveX importer rounds RX frequencies to five
decimal places. After import, manually restore the six-decimal RX values from
the CSV before sending to the radio; the TX values import at full precision.
Reading channels back into the editor also rounds frequencies, so restore the
six-decimal RX and TX values before sending them again. Hardware tuning
accuracy at these frequencies has not been verified.
The APRS list supplies frequencies only, not APRS configuration. The 10 m
and 6 m channels in WaveX file 22 are outside the DM-32UV's normal transmit bands;
reception on those frequencies is not verified. Check equipment requirements
and permitted use for Freenet, LPD and marine channels before operating.

qDMR lists 07 and 08 (airband AM) and 09 (broadcast wide FM) have no WaveX CSV
here: the Zones & channels editor cannot select those modes. Its FM wide
setting should not be treated as broadcast wide FM.

`WaveX-Channels/24 - stuttgart_ysf_repeaters_50km.csv` contains the listed
Yaesu System Fusion repeaters within 50 km of Stuttgart centre (48.7758 N,
9.1829 E), using great-circle distances to the published repeater coordinates.
The six channels cover DB0MTZ (27.6 km), DB0GK (28.4 km), DB0TEK (29.6 km),
DB0BAC (39.8 km, two bands), and DB0ROB (39.9 km). Data was checked on
10 December 2026 against [repeatermap.de](https://repeatermap.de/) and
[afu.tools](https://afu.tools/relais/baden-wuerttemberg); repeater availability
and access settings can change.

Import these CSV files into the [WaveX Zones & channels editor](https://wavexradio.com/dm32/zones)
on WaveX 1.1 or later. The repeater channels in file 24 are YSF, not DMR, and require
YSF-capable firmware and the voice codec. Check the frequencies and any DG-ID
requirements with the repeater operator before use. The editor's **Send to
radio** operation replaces the user's existing WaveX zones; read and preserve
them first.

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
reported as errors. The output file is excluded from subsequent directory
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

## Merge the WaveX CSV files

`Scripts/merge_wavex_csv.py` combines WaveX Zones & channels CSV files into a
single CSV file. It requires only Python 3:

```sh
python Scripts/merge_wavex_csv.py WaveX-Channels
```

By default, the combined file is written to
`WaveX-Channels/combined_wavex.csv`; pass a second argument or `--output` to
choose another destination. As with the qDMR merger, `--files` merges only the
listed files, in the order given:

```sh
python Scripts/merge_wavex_csv.py --files \
  "WaveX-Channels/01 - pmr446.csv" \
  "WaveX-Channels/02 - dmr446.csv" \
  --output Scripts/selected.csv
```

In directory mode, files are merged in alphabetical filename order, ignoring
case, and channels keep their order within each file. Rerunning the command
ignores the previous output file. Every input must have the WaveX header
(`Name,RX MHz,TX MHz,Mode,Wide,RX tone,TX tone,TG / ID,Call,CC,TS`, in any
column order), so other CSV formats are rejected rather than mixed in. Field
values are copied unchanged, so the six-decimal Freenet frequencies are kept,
but the WaveX importer still rounds them as described above. The script
rejects more than 4,000 channels, the radio's limit.

Importing the merged file in the editor's new-zone mode creates a single zone
named after the file. To keep one zone per list, import the individual files
instead.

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
