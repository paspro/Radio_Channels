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

## Run the tests

```sh
cd Scripts
python -m unittest -v
```

## License

This project is licensed under the GNU General Public License, version 3
(GPL-3.0-only). See the [official license text](https://www.gnu.org/licenses/gpl-3.0.html).
