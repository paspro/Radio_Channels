#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Merge QDMR YAML files from a directory into one codeplug YAML file.

Usage:
    python merge_qdmr_yaml.py INPUT_DIRECTORY [OUTPUT_FILE]
    python merge_qdmr_yaml.py --files INPUT_FILE [INPUT_FILE ...] [--output OUTPUT_FILE]

The default output is INPUT_DIRECTORY/combined_qdmr.yaml. That output file is
excluded from future input scans, so the script can be run repeatedly.
Input filenames are sorted alphabetically without regard to case; ties are
ordered by the original filename. Entries retain their order within each file.
With --files, only the specified files are merged in argument order; the
default output is combined_qdmr.yaml beside the first selected file.
DMR contacts and group lists with the same name and identical properties are
merged, and references are redirected to the first definition. Same-name
definitions with different properties are rejected. Values that qdmr tags
`!default` keep the tag in the output.
RadioFoundry's radioFoundry blocks are merged too: a channel's block keeps
its mode and settings, and its fallback channel and system follow any
renamed IDs. The top-level blocks' systems are combined with unique IDs,
and their mode settings must agree.
"""

import argparse
import copy
import re
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError as exc:
    raise SystemExit(
        "PyYAML is required. Install it with: python -m pip install PyYAML"
    ) from exc


class Default:
    """A value tagged `!default`, as qdmr writes for settings left at their default."""

    def __init__(self, value: Any) -> None:
        self.value = value

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Default) and self.value == other.value

    def __repr__(self) -> str:
        return f"Default({self.value!r})"


class _Loader(yaml.SafeLoader):
    pass


class _Dumper(yaml.SafeDumper):
    pass


def _construct_default(loader: yaml.SafeLoader, node: yaml.Node) -> Default:
    if isinstance(node, yaml.ScalarNode):
        return Default(loader.construct_scalar(node))
    if isinstance(node, yaml.SequenceNode):
        return Default(loader.construct_sequence(node, deep=True))
    return Default(loader.construct_mapping(node, deep=True))


def _represent_default(dumper: yaml.SafeDumper, data: Default) -> yaml.Node:
    if isinstance(data.value, dict):
        return dumper.represent_mapping("!default", data.value)
    if isinstance(data.value, list):
        return dumper.represent_sequence("!default", data.value)
    return dumper.represent_scalar("!default", str(data.value))


# Only true and false are booleans, so words such as `off` stay as written.
_BOOL_TAG = "tag:yaml.org,2002:bool"
for _cls in (_Loader, _Dumper):
    _cls.yaml_implicit_resolvers = {
        key: [(tag, rx) for tag, rx in resolvers if tag != _BOOL_TAG]
        for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }
    _cls.add_implicit_resolver(
        _BOOL_TAG, re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF")
    )

_Loader.add_constructor("!default", _construct_default)
_Dumper.add_representer(Default, _represent_default)


def load_yaml(text: str) -> Any:
    """Parse qdmr YAML, keeping `!default` values."""
    return yaml.load(text, Loader=_Loader)


def dump_yaml(data: Any) -> str:
    """Write YAML, restoring `!default` values."""
    return yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True)


ID_SECTIONS = ("channels", "contacts", "groupLists", "zones")
WRAPPED_ID_SECTIONS = ("channels", "contacts")
POWER_ORDER = {"Min": 0, "Low": 1, "Mid": 2, "High": 3, "Turbo": 4}


def _record_data(section: str, record: Any, source: Path) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError(f"{source.name}: entries in {section} must be mappings")

    if section in WRAPPED_ID_SECTIONS:
        if len(record) != 1:
            raise ValueError(
                f"{source.name}: entries in {section} must have one type key"
            )
        data = next(iter(record.values()))
    else:
        data = record

    if not isinstance(data, dict):
        raise ValueError(f"{source.name}: entries in {section} must contain mappings")
    return data


def _unique_id(
    original_id: str, source: Path, used_ids: set[str]
) -> str:
    if original_id not in used_ids:
        used_ids.add(original_id)
        return original_id

    base = f"{original_id}_{source.stem}"
    candidate = base
    suffix = 2
    while candidate in used_ids:
        candidate = f"{base}_{suffix}"
        suffix += 1
    used_ids.add(candidate)
    return candidate


def _prepare_document(
    document: dict[str, Any],
    source: Path,
    used_ids: dict[str, set[str]],
) -> dict[str, Any]:
    result = copy.deepcopy(document)
    id_maps: dict[str, dict[str, str]] = {}

    for section in ID_SECTIONS:
        records = result.get(section, [])
        if not isinstance(records, list):
            raise ValueError(f"{source.name}: {section} must be a list")

        id_map: dict[str, str] = {}
        for record in records:
            data = _record_data(section, record, source)
            original_id = data.get("id")
            if not isinstance(original_id, str):
                raise ValueError(f"{source.name}: every {section} entry needs a string id")
            if original_id in id_map:
                raise ValueError(
                    f"{source.name}: duplicate {section} id {original_id!r}"
                )
            new_id = _unique_id(original_id, source, used_ids[section])
            data["id"] = new_id
            id_map[original_id] = new_id
        id_maps[section] = id_map

    for channel_entry in result.get("channels", []):
        channel = _record_data("channels", channel_entry, source)
        for field, section in (("contact", "contacts"), ("groupList", "groupLists")):
            reference = channel.get(field)
            if reference is not None:
                if reference not in id_maps[section]:
                    raise ValueError(
                        f"{source.name}: channel references unknown "
                        f"{section} id {reference!r}"
                    )
                channel[field] = id_maps[section][reference]

    for group_list in result.get("groupLists", []):
        contacts = group_list.get("contacts", [])
        if not isinstance(contacts, list):
            raise ValueError(f"{source.name}: group-list contacts must be a list")
        for index, reference in enumerate(contacts):
            if reference not in id_maps["contacts"]:
                raise ValueError(
                    f"{source.name}: group list references unknown contact id "
                    f"{reference!r}"
                )
            contacts[index] = id_maps["contacts"][reference]

    for zone in result.get("zones", []):
        for bank in ("A", "B"):
            channel_ids = zone.get(bank, [])
            if not isinstance(channel_ids, list):
                raise ValueError(f"{source.name}: zone {bank} bank must be a list")
            for index, reference in enumerate(channel_ids):
                if reference not in id_maps["channels"]:
                    raise ValueError(
                        f"{source.name}: zone references unknown channel id "
                        f"{reference!r}"
                    )
                channel_ids[index] = id_maps["channels"][reference]

    _prepare_radiofoundry(result, source, used_ids, id_maps["channels"])
    return result


def _prepare_radiofoundry(
    document: dict[str, Any],
    source: Path,
    used_ids: dict[str, set[str]],
    channel_map: dict[str, str],
) -> None:
    """Give the radioFoundry systems unique IDs and follow renamed channel and system IDs."""

    def channel_ref(reference: Any, where: str) -> Any:
        if reference is None:
            return None
        if reference not in channel_map:
            raise ValueError(
                f"{source.name}: {where} references unknown channel id {reference!r}"
            )
        return channel_map[reference]

    top = document.get("radioFoundry")
    if top is not None and not isinstance(top, dict):
        raise ValueError(f"{source.name}: the radioFoundry block must be a mapping")
    system_map: dict[str, str] = {}
    systems = (top or {}).get("systems")
    if systems is not None:
        if not isinstance(systems, list):
            raise ValueError(f"{source.name}: radioFoundry systems must be a list")
        for system in systems:
            if not isinstance(system, dict) or not isinstance(system.get("id"), str):
                raise ValueError(
                    f"{source.name}: every radioFoundry system needs a string id"
                )
            if system["id"] in system_map:
                raise ValueError(
                    f"{source.name}: duplicate radioFoundry system id {system['id']!r}"
                )
            new_id = _unique_id(system["id"], source, used_ids["systems"])
            system_map[system["id"]] = new_id
            system["id"] = new_id
        for system in systems:
            if "fallback" in system:
                system["fallback"] = channel_ref(system["fallback"], "a radioFoundry system")

    for entry in document.get("channels", []):
        block = _record_data("channels", entry, source).get("radioFoundry")
        if block is None:
            continue
        if not isinstance(block, dict):
            raise ValueError(f"{source.name}: a channel's radioFoundry block must be a mapping")
        if "fallback" in block:
            block["fallback"] = channel_ref(block["fallback"], "a channel's radioFoundry fallback")
        reference = block.get("system")
        if reference is not None:
            if reference not in system_map:
                raise ValueError(
                    f"{source.name}: a channel references unknown radioFoundry system "
                    f"{reference!r}"
                )
            block["system"] = system_map[reference]


def _merge_radiofoundry(target: dict[str, Any], source_block: dict[str, Any], source: Path) -> None:
    """Combine top-level radioFoundry blocks: systems appended, mode settings per mode."""
    for key, value in source_block.items():
        if key == "systems" and isinstance(value, list):
            target.setdefault("systems", []).extend(copy.deepcopy(value))
        elif key == "modeSettings" and isinstance(value, dict):
            settings = target.setdefault("modeSettings", {})
            for mode, values in value.items():
                if mode in settings and settings[mode] != values:
                    raise ValueError(
                        f"conflicting radioFoundry {mode} mode settings in {source.name}"
                    )
                settings.setdefault(mode, copy.deepcopy(values))
        elif key not in target:
            target[key] = copy.deepcopy(value)
        elif target[key] != value:
            raise ValueError(f"conflicting radioFoundry {key!r} in {source.name}")


def _merge_settings(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key, value in source.items():
        if key not in target:
            target[key] = copy.deepcopy(value)
            continue

        existing = target[key]
        if isinstance(existing, dict) and isinstance(value, dict):
            _merge_settings(existing, value)
        elif existing == value:
            continue
        elif key == "power" and existing in POWER_ORDER and value in POWER_ORDER:
            target[key] = min((existing, value), key=POWER_ORDER.get)
        else:
            raise ValueError(
                f"conflicting settings for {key!r}: {existing!r} and {value!r}"
            )


def _deduplicate_named(
    document: dict[str, Any],
    source: Path,
    known: dict[str, dict[str, tuple[dict[str, Any], Path]]],
) -> None:
    remapped: dict[str, dict[str, str]] = {"contacts": {}, "groupLists": {}}
    for section in ("contacts", "groupLists"):
        retained = []
        for record in document.get(section, []):
            if section == "contacts" and "dmr" not in record:
                retained.append(record)
                continue
            data = _record_data(section, record, source)
            if section == "groupLists" and "contacts" in data:
                data["contacts"] = [
                    remapped["contacts"].get(contact, contact)
                    for contact in data["contacts"]
                ]
            name = data.get("name")
            if not isinstance(name, str):
                retained.append(record)
                continue
            previous = known[section].get(name)
            if previous is None:
                known[section][name] = (data, source)
                retained.append(record)
                continue
            canonical, first_source = previous
            if ({key: value for key, value in data.items() if key != "id"}
                    != {key: value for key, value in canonical.items() if key != "id"}):
                raise ValueError(
                    f"conflicting {section} name {name!r} in "
                    f"{first_source.name} and {source.name}"
                )
            remapped[section][data["id"]] = canonical["id"]
        if section in document:
            document[section] = retained

    for entry in document.get("channels", []):
        channel = _record_data("channels", entry, source)
        for field, section in (("contact", "contacts"), ("groupList", "groupLists")):
            reference = channel.get(field)
            if reference in remapped[section]:
                channel[field] = remapped[section][reference]


def merge_directory(input_directory: Path, output_file: Path) -> dict[str, Any]:
    input_directory = input_directory.resolve()
    output_file = output_file.resolve()
    if not input_directory.is_dir():
        raise ValueError(f"input directory does not exist: {input_directory}")

    input_files = sorted(
        (
            path
            for pattern in ("*.yaml", "*.yml")
            for path in input_directory.glob(pattern)
            if path.resolve() != output_file
        ),
        key=lambda path: (path.name.casefold(), path.name),
    )
    if not input_files:
        raise ValueError(f"no YAML input files found in {input_directory}")

    return _merge_files(input_files, f"YAML files in {input_directory}")


def merge_files(input_files: list[Path]) -> dict[str, Any]:
    """Merge the specified YAML files in the order provided."""
    resolved_files = [path.resolve() for path in input_files]
    if not resolved_files:
        raise ValueError("no YAML input files specified")
    if len(set(resolved_files)) != len(resolved_files):
        raise ValueError("the same input file was specified more than once")

    for source in resolved_files:
        if not source.is_file():
            raise ValueError(f"input file does not exist: {source}")
        if source.suffix.lower() not in {".yaml", ".yml"}:
            raise ValueError(f"input file must have a .yaml or .yml extension: {source}")

    return _merge_files(resolved_files, "the specified YAML files")


def _merge_files(input_files: list[Path], source_description: str) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    used_ids = {section: set() for section in (*ID_SECTIONS, "systems")}
    known_names: dict[str, dict[str, tuple[dict[str, Any], Path]]] = {
        "contacts": {},
        "groupLists": {},
    }

    for source in input_files:
        try:
            document = load_yaml(source.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ValueError(f"invalid YAML in {source.name}: {exc}") from exc

        if not isinstance(document, dict):
            raise ValueError(f"{source.name}: the YAML document must be a mapping")
        prepared = _prepare_document(document, source, used_ids)
        _deduplicate_named(prepared, source, known_names)

        for section, value in prepared.items():
            if section in ID_SECTIONS:
                merged.setdefault(section, []).extend(value)
            elif section == "settings":
                if not isinstance(value, dict):
                    raise ValueError(f"{source.name}: settings must be a mapping")
                _merge_settings(merged.setdefault(section, {}), value)
            elif section == "radioFoundry" and value is not None:
                _merge_radiofoundry(merged.setdefault(section, {}), value, source)
            elif section not in merged:
                merged[section] = copy.deepcopy(value)
            elif isinstance(merged[section], list) and isinstance(value, list):
                merged[section].extend(copy.deepcopy(value))
            elif merged[section] != value:
                raise ValueError(
                    f"conflicting top-level values for {section!r} in {source.name}"
                )

    if not merged.get("channels"):
        raise ValueError(f"no channels found in {source_description}")
    return merged


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input_directory",
        nargs="?",
        type=Path,
        help="directory of QDMR YAML files",
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        type=Path,
        help="destination YAML file in directory mode",
    )
    parser.add_argument(
        "--files",
        nargs="+",
        type=Path,
        metavar="FILE",
        help="merge only these YAML files, in the order specified",
    )
    parser.add_argument(
        "-o",
        "--output",
        dest="output_option",
        type=Path,
        help="destination YAML file",
    )
    args = parser.parse_args()

    try:
        if args.files is not None:
            if args.input_directory is not None or args.output_file is not None:
                parser.error("--files cannot be combined with positional arguments")
            output_file = (
                args.output_option
                or args.files[0].parent / "combined_qdmr.yaml"
            )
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
                or args.input_directory / "combined_qdmr.yaml"
            )
            merged = merge_directory(args.input_directory, output_file)

        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(
            dump_yaml(merged),
            encoding="utf-8",
        )
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Merged {len(merged['channels'])} channels into {output_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
