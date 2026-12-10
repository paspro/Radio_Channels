#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Merge AnyTone CPS channel, zone and scan-list CSV files from a directory.

Usage:
    python merge_anytone_csv.py INPUT_DIRECTORY [OUTPUT_DIRECTORY]

Each set of input files shares a prefix: NAME-Channel.CSV, with optional
NAME-DMRZone.CSV and NAME-ScanList.CSV. Sets are merged in alphabetical order
of their filenames, without regard to case; ties are ordered by the original
filename. Rows retain their order within each file and are renumbered.

The merged files are written to OUTPUT_DIRECTORY (default: INPUT_DIRECTORY) as
Channel.CSV, DMRZone.CSV and ScanList.CSV. These names do not match the input
patterns, so the script can be run repeatedly.

Channel, zone and scan-list names must be unique across all input files, as the
CPS resolves zone and scan-list members by channel name. Every zone and
scan-list member and every channel scan-list reference must exist in the
merged output.
"""

import argparse
import csv
import sys
from pathlib import Path

FILE_TYPES = {
    "channels": ("-Channel.CSV", "Channel.CSV", "Channel Name"),
    "zones": ("-DMRZone.CSV", "DMRZone.CSV", "Zone Name"),
    "scanlists": ("-ScanList.CSV", "ScanList.CSV", "Scan List Name"),
}
MEMBER_PREFIXES = {"zones": "Zone Channel Member", "scanlists": "Scan Channel Member"}


def _sort_key(path: Path) -> tuple[str, str]:
    return path.name.casefold(), path.name


def _find_inputs(input_directory: Path, suffix: str) -> dict[str, Path]:
    """Return input files with the given suffix, keyed by their case-folded prefix."""
    files: dict[str, Path] = {}
    for path in input_directory.iterdir():
        if not path.is_file() or not path.name.casefold().endswith(suffix.casefold()):
            continue
        prefix = path.name[: -len(suffix)]
        if not prefix:
            continue
        key = prefix.casefold()
        if key in files:
            raise ValueError(
                f"ambiguous input files: {files[key].name} and {path.name}"
            )
        files[key] = path
    return files


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path.name}: missing header row")
        rows = list(reader)
    for line, row in enumerate(rows, 2):
        if None in row or None in row.values():
            raise ValueError(f"{path.name}: line {line} does not match the header")
    return list(reader.fieldnames), rows


def _merge_type(
    file_type: str, sources: list[Path]
) -> tuple[list[str], list[dict[str, str]]]:
    _, _, name_column = FILE_TYPES[file_type]
    header: list[str] = []
    merged: list[dict[str, str]] = []
    names: dict[str, Path] = {}
    first_source: Path | None = None

    for source in sources:
        fields, rows = _read_csv(source)
        for column in ("No.", name_column):
            if column not in fields:
                raise ValueError(f"{source.name}: missing column {column!r}")
        if first_source is None:
            header, first_source = fields, source
        elif fields != header:
            raise ValueError(
                f"{source.name}: columns differ from {first_source.name}"
            )
        for row in rows:
            name = row[name_column]
            if name in names:
                raise ValueError(
                    f"duplicate {name_column} {name!r} in "
                    f"{names[name].name} and {source.name}"
                )
            names[name] = source
            merged.append(row)

    for number, row in enumerate(merged, 1):
        row["No."] = str(number)
    return header, merged


def _validate_references(merged: dict[str, tuple[list[str], list[dict[str, str]]]]) -> None:
    channels = {
        row["Channel Name"]: (row.get("Receive Frequency"), row.get("Transmit Frequency"))
        for row in merged["channels"][1]
    }

    for file_type, member_prefix in MEMBER_PREFIXES.items():
        if file_type not in merged:
            continue
        name_column = FILE_TYPES[file_type][2]
        for row in merged[file_type][1]:
            members = row.get(member_prefix, "")
            names = members.split("|") if members else []
            rx = row.get(f"{member_prefix} RX Frequency")
            tx = row.get(f"{member_prefix} TX Frequency")
            for label, values in (("RX", rx), ("TX", tx)):
                if values is not None and len(values.split("|") if values else []) != len(names):
                    raise ValueError(
                        f"{name_column} {row[name_column]!r}: {label} frequency "
                        "count does not match the member count"
                    )
            for index, name in enumerate(names):
                if name not in channels:
                    raise ValueError(
                        f"{name_column} {row[name_column]!r} references unknown "
                        f"channel {name!r}"
                    )
                expected_rx, expected_tx = channels[name]
                for values, expected in ((rx, expected_rx), (tx, expected_tx)):
                    if values is not None and expected is not None:
                        if float(values.split("|")[index]) != float(expected):
                            raise ValueError(
                                f"{name_column} {row[name_column]!r}: frequency "
                                f"of {name!r} does not match Channel.CSV"
                            )

    scan_lists = {
        row["Scan List Name"] for row in merged.get("scanlists", ([], []))[1]
    }
    for row in merged["channels"][1]:
        scan_list = row.get("Scan List", "None")
        if scan_list not in ("", "None") and scan_list not in scan_lists:
            raise ValueError(
                f"channel {row['Channel Name']!r} references unknown scan list "
                f"{scan_list!r}"
            )


def merge_directory(
    input_directory: Path,
) -> dict[str, tuple[list[str], list[dict[str, str]]]]:
    """Merge the CSV sets in INPUT_DIRECTORY and return header and rows per type."""
    if not input_directory.is_dir():
        raise ValueError(f"input directory does not exist: {input_directory}")

    inputs = {
        file_type: _find_inputs(input_directory, suffix)
        for file_type, (suffix, _, _) in FILE_TYPES.items()
    }
    if not inputs["channels"]:
        raise ValueError(f"no *-Channel.CSV files found in {input_directory}")

    for file_type in ("zones", "scanlists"):
        for prefix, path in inputs[file_type].items():
            if prefix not in inputs["channels"]:
                raise ValueError(f"{path.name} has no matching *-Channel.CSV file")

    prefixes = sorted(
        inputs["channels"], key=lambda prefix: _sort_key(inputs["channels"][prefix])
    )
    merged = {}
    for file_type in FILE_TYPES:
        sources = [
            inputs[file_type][prefix] for prefix in prefixes if prefix in inputs[file_type]
        ]
        if sources:
            merged[file_type] = _merge_type(file_type, sources)

    _validate_references(merged)
    return merged


def write_outputs(
    merged: dict[str, tuple[list[str], list[dict[str, str]]]],
    output_directory: Path,
) -> list[Path]:
    output_directory.mkdir(parents=True, exist_ok=True)
    written = []
    for file_type, (header, rows) in merged.items():
        path = output_directory / FILE_TYPES[file_type][1]
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            writer.writerows(rows)
        written.append(path)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "input_directory", type=Path, help="directory of AnyTone CPS CSV files"
    )
    parser.add_argument(
        "output_directory",
        nargs="?",
        type=Path,
        help="destination directory (default: INPUT_DIRECTORY)",
    )
    args = parser.parse_args()

    try:
        merged = merge_directory(args.input_directory)
        written = write_outputs(merged, args.output_directory or args.input_directory)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for path, (_, rows) in zip(written, merged.values()):
        print(f"Wrote {len(rows)} rows to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
