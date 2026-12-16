# SPDX-License-Identifier: GPL-3.0-only

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml

from merge_qdmr_yaml import main, merge_directory


class MergeDirectoryTests(unittest.TestCase):
    def test_orders_files_case_insensitively_across_extensions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, channel_id in (
                ("Zulu.yaml", "zulu"),
                ("beta.yml", "beta"),
                ("alpha.yaml", "alpha"),
                ("Alpha.yaml", "upper_alpha"),
            ):
                (root / name).write_text(
                    f"channels:\n  - analog: {{id: {channel_id}}}\n",
                    encoding="utf-8",
                )
            output = root / "combined_qdmr.yaml"
            output.write_text("not valid input: [", encoding="utf-8")

            merged = merge_directory(root, output)

            self.assertEqual(
                [entry["analog"]["id"] for entry in merged["channels"]],
                ["upper_alpha", "alpha", "beta", "zulu"],
            )

    def test_deduplicates_contacts_and_groups_and_remaps_references(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for filename, contact_id, group_id, channel_id in (
                ("a.yaml", "tg", "group", "channel"),
                ("b.yaml", "other_tg", "other_group", "channel"),
                ("c.yaml", "tg", "group", "third_channel"),
            ):
                document = {
                    "contacts": [
                        {"dmr": {"id": contact_id, "name": "TG 99",
                                 "type": "GroupCall", "number": 99}}
                    ],
                    "groupLists": [
                        {"id": group_id, "name": "Simplex", "contacts": [contact_id]}
                    ],
                    "channels": [
                        {"digital": {"id": channel_id, "contact": contact_id,
                                     "groupList": group_id}}
                    ],
                    "zones": [{"id": "zone", "A": [channel_id], "B": []}],
                }
                (root / filename).write_text(yaml.safe_dump(document), encoding="utf-8")

            merged = merge_directory(root, root / "combined_qdmr.yaml")

            self.assertEqual([c["dmr"]["id"] for c in merged["contacts"]], ["tg"])
            self.assertEqual(merged["groupLists"],
                             [{"id": "group", "name": "Simplex", "contacts": ["tg"]}])
            channels = [entry["digital"] for entry in merged["channels"]]
            self.assertEqual(len(channels), 3)
            self.assertEqual(len({channel["id"] for channel in channels}), 3)
            for channel, zone in zip(channels, merged["zones"]):
                self.assertEqual(channel["contact"], "tg")
                self.assertEqual(channel["groupList"], "group")
                self.assertEqual(zone["A"], [channel["id"]])

    def test_radiofoundry_blocks_follow_renamed_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("a.yaml", "b.yaml"):
                (root / name).write_text(
                    "radioFoundry:\n"
                    "  systems:\n"
                    "    - {id: sys1, type: T3, name: Trunk, fallback: plain}\n"
                    "  modeSettings:\n"
                    "    YSF: {callsign: Q0TEST}\n"
                    "channels:\n"
                    "  - analog: {id: plain, name: FM}\n"
                    "  - digital:\n"
                    "      id: ysf\n"
                    "      rxOnly: true\n"
                    "      radioFoundry: {mode: YSF, transmit: true, fallback: plain,"
                    " system: sys1, settings: {txDgid: 0, rxDgid: 0, txVw: false}}\n"
                    "zones:\n"
                    "  - {id: z, name: Z, A: [plain, ysf], B: []}\n",
                    encoding="utf-8",
                )

            merged = merge_directory(root, root / "combined_qdmr.yaml")

            channels = [next(iter(entry.values())) for entry in merged["channels"]]
            self.assertEqual([c["id"] for c in channels], ["plain", "ysf", "plain_b", "ysf_b"])
            self.assertEqual(channels[1]["radioFoundry"]["fallback"], "plain")
            self.assertEqual(channels[3]["radioFoundry"]["fallback"], "plain_b")
            self.assertEqual(channels[3]["radioFoundry"]["system"], "sys1_b")
            self.assertEqual(channels[3]["radioFoundry"]["settings"],
                             {"txDgid": 0, "rxDgid": 0, "txVw": False})
            systems = merged["radioFoundry"]["systems"]
            self.assertEqual([(s["id"], s["fallback"]) for s in systems],
                             [("sys1", "plain"), ("sys1_b", "plain_b")])
            self.assertEqual(merged["radioFoundry"]["modeSettings"], {"YSF": {"callsign": "Q0TEST"}})

    def test_conflicting_radiofoundry_mode_settings_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, call in (("a.yaml", "Q0ONE"), ("b.yaml", "Q0TWO")):
                (root / name).write_text(
                    f"radioFoundry: {{modeSettings: {{YSF: {{callsign: {call}}}}}}}\n"
                    f"channels:\n  - analog: {{id: {name[0]}}}\n",
                    encoding="utf-8",
                )

            with self.assertRaisesRegex(ValueError, "conflicting radioFoundry YSF"):
                merge_directory(root, root / "combined_qdmr.yaml")

    def test_unknown_radiofoundry_fallback_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.yaml").write_text(
                "channels:\n"
                "  - digital: {id: ysf, radioFoundry: {mode: YSF, fallback: missing}}\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "unknown channel id 'missing'"):
                merge_directory(root, root / "combined_qdmr.yaml")

    def test_vox_keeps_off_and_booleans(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.yaml").write_text(
                "channels:\n"
                "  - analog: {id: a, vox: off}\n"
                "  - analog: {id: b, vox: true}\n"
                "  - analog: {id: c, vox: false}\n",
                encoding="utf-8",
            )
            output = root / "combined_qdmr.yaml"

            merged = merge_directory(root, output)

            self.assertEqual(
                [entry["analog"]["vox"] for entry in merged["channels"]],
                ["off", True, False],
            )
            with patch("sys.argv", ["merge_qdmr_yaml.py", str(root), str(output)]), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(main(), 0)
            text = output.read_text(encoding="utf-8")
            for line in ("vox: off\n", "vox: true\n", "vox: false\n"):
                self.assertIn(line, text)

    def test_default_tags_and_vox_off_are_kept(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("a.yaml", "b.yaml"):
                (root / name).write_text(
                    "contacts:\n"
                    "  - dmr: {id: tg99, name: Simplex, type: GroupCall, number: 99,"
                    " ring: !default \"\"}\n"
                    "channels:\n"
                    f"  - digital: {{id: {name[0]}, timeout: !default \"\","
                    " radioId: !default \"\", vox: off, contact: tg99}\n",
                    encoding="utf-8",
                )
            output = root / "combined_qdmr.yaml"

            with patch("sys.argv", ["merge_qdmr_yaml.py", str(root), str(output)]), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(main(), 0)

            text = output.read_text(encoding="utf-8")
            self.assertIn("timeout: !default ''", text)
            self.assertIn("ring: !default ''", text)
            self.assertIn("vox: off", text)
            merged = yaml.safe_load(text.replace("!default ", ""))
            self.assertEqual(len(merged["contacts"]), 1)
            self.assertEqual(
                [entry["digital"]["contact"] for entry in merged["channels"]],
                ["tg99", "tg99"],
            )

    def test_same_name_with_different_contact_or_group_is_rejected(self):
        cases = (
            ("contacts", {"number": 100}),
            ("contacts", {"type": "PrivateCall"}),
            ("groupLists", {"contacts": []}),
        )
        for section, change in cases:
            with self.subTest(section=section, change=change):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    for filename in ("a.yaml", "b.yaml"):
                        contact = {"id": "tg", "name": "TG", "type": "GroupCall",
                                   "number": 99}
                        group = {"id": "group", "name": "Group", "contacts": ["tg"]}
                        if filename == "b.yaml":
                            (contact if section == "contacts" else group).update(change)
                        document = {
                            "contacts": [{"dmr": contact}],
                            "groupLists": [group],
                            "channels": [{"digital": {"id": "channel", "contact": "tg",
                                                      "groupList": "group"}}],
                        }
                        (root / filename).write_text(yaml.safe_dump(document), encoding="utf-8")

                    with self.assertRaisesRegex(ValueError, rf"(?i){section}.*a\.yaml.*b\.yaml"):
                        merge_directory(root, root / "combined_qdmr.yaml")

    def test_distinct_names_with_same_ids_remain_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for filename, name in (("a.yaml", "First"), ("b.yaml", "Second")):
                document = {
                    "contacts": [{"dmr": {"id": "tg", "name": name, "number": 99}}],
                    "groupLists": [{"id": "group", "name": name, "contacts": ["tg"]}],
                    "channels": [{"digital": {"id": "channel", "contact": "tg",
                                              "groupList": "group"}}],
                }
                (root / filename).write_text(yaml.safe_dump(document), encoding="utf-8")

            merged = merge_directory(root, root / "combined_qdmr.yaml")

            self.assertEqual(len(merged["contacts"]), 2)
            self.assertEqual(len(merged["groupLists"]), 2)
            for contact, group, channel in zip(
                merged["contacts"], merged["groupLists"], merged["channels"]
            ):
                self.assertEqual(group["contacts"], [contact["dmr"]["id"]])
                self.assertEqual(channel["digital"]["contact"], contact["dmr"]["id"])
                self.assertEqual(channel["digital"]["groupList"], group["id"])

    def test_cli_merges_only_selected_files_in_argument_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "first.yaml"
            second = root / "second.yaml"
            omitted = root / "omitted.yaml"
            for path, channel_id in (
                (first, "first"),
                (second, "second"),
                (omitted, "omitted"),
            ):
                path.write_text(
                    f"channels:\n  - analog: {{id: {channel_id}}}\n",
                    encoding="utf-8",
                )
            output = root / "selected.yaml"

            with patch(
                "sys.argv",
                [
                    "merge_qdmr_yaml.py",
                    "--files",
                    str(second),
                    str(first),
                    "--output",
                    str(output),
                ],
            ), redirect_stdout(io.StringIO()):
                self.assertEqual(main(), 0)

            merged = yaml.safe_load(output.read_text(encoding="utf-8"))
            self.assertEqual(
                [entry["analog"]["id"] for entry in merged["channels"]],
                ["second", "first"],
            )

    def test_cli_rejects_output_that_overwrites_a_selected_file(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.yaml"
            original = "channels:\n  - analog: {id: original}\n"
            source.write_text(original, encoding="utf-8")

            with patch(
                "sys.argv",
                ["merge_qdmr_yaml.py", "--files", str(source), "--output", str(source)],
            ), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main(), 1)

            self.assertEqual(source.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
