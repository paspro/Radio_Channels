#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Merge WaveX Zones & channels CSV files into one CSV file.

Usage:
    python merge_wavex_csv.py INPUT_DIRECTORY [OUTPUT_FILE]
    python merge_wavex_csv.py --files INPUT_FILE [INPUT_FILE ...] [--output OUTPUT_FILE]

The default output is INPUT_DIRECTORY/combined_wavex.csv. That output file is
excluded from future input scans, so the script can be run repeatedly.
Input filenames are sorted alphabetically without regard to case; ties are
ordered by the original filename. Channels retain their order within each file.
With --files, only the specified files are merged in argument order; the
default output is combined_wavex.csv beside the first selected file.
Every input must have the WaveX CSV header (columns may be in any order).
Field values are copied verbatim, so frequency precision is preserved.
"""

import argparse
import csv
import sys
from pathlib import Path

HEADER = [
    "Name", "RX MHz", "TX MHz", "Mode", "Wide", "RX tone", "TX tone",
    "TG / ID", "Call", "CC", "TS",
]
MAX_CHANNELS = 4000
DEFAULT_OUTPUT = "combined_wavex.csv"


def _read_channels(source: Path) -> list[list[str]]:
    try:
        text = source.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{source.name}: not UTF-8 text") from exc

    rows = [
        [field.strip() for field in row]
        for row in csv.reader(text.splitlines())
        if any(field.strip() for field in row)
    ]
    if not rows:
        raise ValueError(f"{source.name}: the file is empty")

    header = rows[0]
    if sorted(header) != sorted(HEADER):
        raise ValueError(
            f"{source.name}: not a WaveX CSV file; expected the columns "
            f"{', '.join(HEADER)}"
        )
    order = [header.index(column) for column in HEADER]

    channels = []
    for line, row in enumerate(rows[1:], start=2):
        if len(row) != len(HEADER):
            raise ValueError(
                f"{source.name}, row {line}: expected {len(HEADER)} fields, "
                f"found {len(row)}"
            )
        channel = [row[index] for index in order]
        try:
            float(channel[1])
        except ValueError:
            raise ValueError(
                f"{source.name}, row {line}: invalid RX frequency {channel[1]!r}"
            ) from None
        channels.append(channel)
    return channels


def merge_directory(input_directory: Path, output_file: Path) -> list[list[str]]:
    input_directory = input_directory.resolve()
    output_file = output_file.resolve()
    if not input_directory.is_dir():
        raise ValueError(f"input directory does not exist: {input_directory}")

    input_files = sorted(
        (
            path
            for path in input_directory.iterdir()
            if path.is_file()
            and path.suffix.lower() == ".csv"
            and path.resolve() != output_file
        ),
        key=lambda path: (path.name.casefold(), path.name),
    )
    if not input_files:
        raise ValueError(f"no CSV input files found in {input_directory}")
    return _merge_files(input_files, f"CSV files in {input_directory}")


def merge_files(input_files: list[Path]) -> list[list[str]]:
    """Merge the specified CSV files in the order provided."""
    resolved_files = [path.resolve() for path in input_files]
    if not resolved_files:
        raise ValueError("no CSV input files specified")
    if len(set(resolved_files)) != len(resolved_files):
        raise ValueError("the same input file was specified more than once")
    for source in resolved_files:
        if not source.is_file():
            raise ValueError(f"input file does not exist: {source}")
        if source.suffix.lower() != ".csv":
            raise ValueError(f"input file must have a .csv extension: {source}")
    return _merge_files(resolved_files, "the specified CSV files")


def _merge_files(input_files: list[Path], source_description: str) -> list[list[str]]:
    channels = []
    for source in input_files:
        channels.extend(_read_channels(source))
    if not channels:
        raise ValueError(f"no channels found in {source_description}")
    if len(channels) > MAX_CHANNELS:
        raise ValueError(
            f"{len(channels)} channels exceed the WaveX limit of {MAX_CHANNELS}"
        )
    return channels


def write_csv(channels: list[list[str]], output_file: Path) -> None:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with output_file.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(channels)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input_directory",
        nargs="?",
        type=Path,
        help="directory of WaveX CSV files",
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        type=Path,
        help="destination CSV file in directory mode",
    )
    parser.add_argument(
        "--files",
        nargs="+",
        type=Path,
        metavar="FILE",
        help="merge only these CSV files, in the order specified",
    )
    parser.add_argument(
        "-o",
        "--output",
        dest="output_option",
        type=Path,
        help="destination CSV file",
    )
    args = parser.parse_args()

    try:
        if args.files is not None:
            if args.input_directory is not None or args.output_file is not None:
                parser.error("--files cannot be combined with positional arguments")
            output_file = args.output_option or args.files[0].parent / DEFAULT_OUTPUT
            if output_file.resolve() in {path.resolve() for path in args.files}:
                raise ValueError("output file must not be one of the selected input files")
            channels = merge_files(args.files)
        else:
            if args.input_directory is None:
                parser.error("provide INPUT_DIRECTORY or use --files")
            if args.output_file is not None and args.output_option is not None:
                parser.error("specify the output file either positionally or with --output")
            output_file = (
                args.output_option
                or args.output_file
                or args.input_directory / DEFAULT_OUTPUT
            )
            channels = merge_directory(args.input_directory, output_file)

        write_csv(channels, output_file)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Merged {len(channels)} channels into {output_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
