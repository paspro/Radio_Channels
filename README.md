# Radio Channels

This repository contains QDMR-compatible YAML channel definitions, the same
channel lists as AnyTone AT-D890UV CPS CSV files, and Python utilities to
merge them and to convert a YAML codeplug to a RadioFoundry codeplug image.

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
