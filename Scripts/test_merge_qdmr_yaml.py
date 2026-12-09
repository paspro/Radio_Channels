# SPDX-License-Identifier: GPL-3.0-only

import tempfile
import unittest
from pathlib import Path

import yaml

from merge_qdmr_yaml import merge_directory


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


if __name__ == "__main__":
    unittest.main()
