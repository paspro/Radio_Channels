# Radio Channels

This repository contains QDMR-compatible YAML channel definitions and a
Python utility for combining them into a single codeplug YAML file.

## Channel files

The `qDMR-Channels/` directory contains channel lists organized by use,
including PMR446, Freenet, marine and aircraft channels, and IARU Region 1
amateur-radio channels. Files may define settings, channels, DMR contacts,
group lists, and zones. YAML comments in these files provide context for
specific channel plans and operating restrictions.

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

## Run the tests

```sh
cd Scripts
python -m unittest -v
```

## License

This project is licensed under the GNU General Public License, version 3
(GPL-3.0-only). See the [official license text](https://www.gnu.org/licenses/gpl-3.0.html).
