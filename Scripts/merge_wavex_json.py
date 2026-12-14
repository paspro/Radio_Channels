#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Merge WaveX DM-32 channel manager JSON files into one JSON file.

Usage:
    python merge_wavex_json.py INPUT_DIRECTORY [OUTPUT_FILE]
    python merge_wavex_json.py --files INPUT_FILE [INPUT_FILE ...] [--output OUTPUT_FILE]

The default output is INPUT_DIRECTORY/combined_wavex.json. That output file is
excluded from future input scans, so the script can be run repeatedly.
Input filenames are sorted alphabetically without regard to case; ties are
ordered by the original filename. With --files, only the specified files are
merged in argument order; the default output is combined_wavex.json beside
the first selected file.

Channel records are appended in file order and every zone keeps its own
channels, with member indices shifted to the merged record list. Zone names
must be unique. Receive talk group list slots, contacts, talk group names,
repeaters, satellites, identity, settings and the other single-valued
sections are combined; empty values give way to filled ones, and conflicting
values are reported as errors.
"""

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

FORMAT = "wavex-dm32-channel-manager"
VERSION = 1
DEFAULT_OUTPUT = "combined_wavex.json"
MAX_CHANNELS = 4000
# Lists appended across files, dropping entries identical to an earlier one.
# Any other top-level value must agree across files; None gives way to a value.
APPENDED_LISTS = ("contacts", "talkgroupNames", "repeaters", "satellites")


def _load(source: Path) -> dict[str, Any]:
    try:
        document = json.loads(source.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as exc:
        raise ValueError(f"{source.name}: not UTF-8 text") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {source.name}: {exc}") from exc

    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise ValueError(
            f"{source.name}: not a WaveX channel manager file "
            f'(expected "format": "{FORMAT}")'
        )
    if document.get("version") != VERSION:
        raise ValueError(
            f"{source.name}: unsupported version {document.get('version')!r}; "
            f"expected {VERSION}"
        )
    for section in ("zones", "records"):
        if not isinstance(document.get(section, []), list):
            raise ValueError(f"{source.name}: {section} must be a list")
    if document.get("memories"):
        raise ValueError(
            f"{source.name}: memories are not supported by the merger; "
            "remove them before merging"
        )
    return document


def _is_empty_rxg(slot: Any) -> bool:
    return isinstance(slot, dict) and not slot.get("name") and not slot.get("tgs")


def _merge_rxg(target: list[Any], slots: Any, source: Path) -> None:
    if not isinstance(slots, list):
        raise ValueError(f"{source.name}: rxg must be a list")
    for index, slot in enumerate(slots):
        if index >= len(target):
            target.append(copy.deepcopy(slot))
        elif _is_empty_rxg(target[index]):
            target[index] = copy.deepcopy(slot)
        elif not _is_empty_rxg(slot) and slot != target[index]:
            raise ValueError(
                f"{source.name}: receive talk group list {index + 1} conflicts "
                "with an earlier file"
            )


def _merge_identity(
    merged: dict[str, Any], identity: Any, source: Path
) -> None:
    current = merged.get("identity")
    if current is None or (
        not current.get("known") and isinstance(identity, dict) and identity.get("known")
    ):
        merged["identity"] = copy.deepcopy(identity)
    elif isinstance(identity, dict) and identity.get("known") and identity != current:
        raise ValueError(f"{source.name}: identity conflicts with an earlier file")


def _merge_settings(target: dict[str, Any], value: Any, source: Path, path: str) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"{source.name}: {path} must be an object")
    for key, item in value.items():
        if key not in target:
            target[key] = copy.deepcopy(item)
        elif isinstance(target[key], dict) and isinstance(item, dict):
            _merge_settings(target[key], item, source, f"{path}.{key}")
        elif target[key] != item:
            raise ValueError(
                f"{source.name}: {path}.{key} is {item!r}, but an earlier file "
                f"has {target[key]!r}"
            )


def merge_directory(input_directory: Path, output_file: Path) -> dict[str, Any]:
    input_directory = input_directory.resolve()
    output_file = output_file.resolve()
    if not input_directory.is_dir():
        raise ValueError(f"input directory does not exist: {input_directory}")

    input_files = sorted(
        (
            path
            for path in input_directory.iterdir()
            if path.is_file()
            and path.suffix.lower() == ".json"
            and path.resolve() != output_file
        ),
        key=lambda path: (path.name.casefold(), path.name),
    )
    if not input_files:
        raise ValueError(f"no JSON input files found in {input_directory}")
    return _merge_files(input_files, f"JSON files in {input_directory}")


def merge_files(input_files: list[Path]) -> dict[str, Any]:
    """Merge the specified JSON files in the order provided."""
    resolved_files = [path.resolve() for path in input_files]
    if not resolved_files:
        raise ValueError("no JSON input files specified")
    if len(set(resolved_files)) != len(resolved_files):
        raise ValueError("the same input file was specified more than once")
    for source in resolved_files:
        if not source.is_file():
            raise ValueError(f"input file does not exist: {source}")
        if source.suffix.lower() != ".json":
            raise ValueError(f"input file must have a .json extension: {source}")
    return _merge_files(resolved_files, "the specified JSON files")


def _merge_files(input_files: list[Path], source_description: str) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    zone_sources: dict[str, str] = {}
    mem_known = True

    for source in input_files:
        document = _load(source)
        records = document.get("records", [])
        offset = len(merged.get("records", []))

        for key, value in document.items():
            if key == "records":
                merged.setdefault("records", []).extend(copy.deepcopy(records))
            elif key == "zones":
                zones = merged.setdefault("zones", [])
                for zone in value:
                    if not isinstance(zone, dict):
                        raise ValueError(f"{source.name}: zones must be objects")
                    name = zone.get("name")
                    if name in zone_sources:
                        raise ValueError(
                            f"{source.name}: zone name {name!r} is already used "
                            f"in {zone_sources[name]}"
                        )
                    zone_sources[name] = source.name
                    members = zone.get("members", [])
                    if not isinstance(members, list) or not all(
                        isinstance(member, int) and 0 <= member < len(records)
                        for member in members
                    ):
                        raise ValueError(
                            f"{source.name}: zone {name!r} references a channel "
                            "that is not in the file"
                        )
                    zone = copy.deepcopy(zone)
                    zone["members"] = [member + offset for member in members]
                    zones.append(zone)
            elif key == "rxg":
                _merge_rxg(merged.setdefault("rxg", []), value, source)
            elif key == "identity":
                _merge_identity(merged, value, source)
            elif key == "settings":
                _merge_settings(merged.setdefault("settings", {}), value, source, key)
            elif key == "saved":
                if isinstance(value, str) and value > merged.get("saved", ""):
                    merged["saved"] = value
                else:
                    merged.setdefault("saved", value)
            elif key == "memKnown":
                mem_known = mem_known and bool(value)
                merged["memKnown"] = mem_known
            elif key == "memories":
                merged.setdefault("memories", [])
            elif key in APPENDED_LISTS:
                if not isinstance(value, list):
                    raise ValueError(f"{source.name}: {key} must be a list")
                target = merged.setdefault(key, [])
                target.extend(copy.deepcopy(item) for item in value if item not in target)
            elif key not in merged or merged[key] is None:
                merged[key] = copy.deepcopy(value)
            elif value is not None and value != merged[key]:
                raise ValueError(
                    f"{source.name}: {key} is {value!r}, but an earlier file "
                    f"has {merged[key]!r}"
                )

    if not merged.get("records"):
        raise ValueError(f"no channels found in {source_description}")
    if len(merged["records"]) > MAX_CHANNELS:
        raise ValueError(
            f"{len(merged['records'])} channels exceed the WaveX limit of "
            f"{MAX_CHANNELS}"
        )
    return merged


def write_json(merged: dict[str, Any], output_file: Path) -> None:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(
        json.dumps(merged, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input_directory",
        nargs="?",
        type=Path,
        help="directory of WaveX JSON files",
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        type=Path,
        help="destination JSON file in directory mode",
    )
    parser.add_argument(
        "--files",
        nargs="+",
        type=Path,
        metavar="FILE",
        help="merge only these JSON files, in the order specified",
    )
    parser.add_argument(
        "-o",
        "--output",
        dest="output_option",
        type=Path,
        help="destination JSON file",
    )
    args = parser.parse_args()

    try:
        if args.files is not None:
            if args.input_directory is not None or args.output_file is not None:
                parser.error("--files cannot be combined with positional arguments")
            output_file = args.output_option or args.files[0].parent / DEFAULT_OUTPUT
            if output_file.resolve() in {path.resolve() for path in args.files}:
                raise ValueError("output file must not be one of the selected input files")
            merged = merge_files(args.files)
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
            merged = merge_directory(args.input_directory, output_file)
        write_json(merged, output_file)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(
        f"Merged {len(merged['records'])} channels in {len(merged['zones'])} "
        f"zones into {output_file}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
