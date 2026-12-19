"""Contract checks for the reproducibility comparison, without building Rust."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import repro214 as repro

COMMIT = "a" * 40
FOLDER = "DUR-Next-2.1.4-dev-Linux-x64"
MEMBER = f"{FOLDER}/dur-next"


def sample(lane):
    value = repro.digest(b"sample")
    return {"schema": 1, "profile": repro.PROFILE, "variant": "Linux-x64", "lane": lane,
            "commit": COMMIT, "tree": "b" * 40, "source_date_epoch": "1234", "cli": value,
            "build": {"rustc": f"release: {repro.PIN}\nhost: x86_64-unknown-linux-gnu",
                      "cargo": f"cargo {repro.PIN}", "image_version": "1"},
            "archive": {**value, "name": f"{FOLDER}.zip", "python": "3.12.0", "zlib": "1.3.2",
                        "members": {MEMBER: value}}}


class ReproTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b = sample("a"), sample("b")

    def test_fetch_is_pinned_and_does_not_change_offline_build_environment(self):
        src = Path("exact-source")
        environment = {"CARGO_HOME": "isolated-cargo", "CARGO_NET_OFFLINE": "true"}
        with patch.object(repro, "cmd", return_value="") as cmd:
            repro.fetch_compiler_deps(Path("pinned-cargo"), src, environment)
        cmd.assert_called_once_with(
            [Path("pinned-cargo"), "fetch", "--locked"], src,
            {"CARGO_HOME": "isolated-cargo", "CARGO_NET_OFFLINE": "false"},
            capture=True,
        )
        self.assertEqual(environment["CARGO_NET_OFFLINE"], "true")

    def test_equal_records(self):
        r = repro.compare_pair(self.a, self.b)
        self.assertTrue(r["reproducible"])
        self.assertTrue(r["zip_comparable"])
        self.assertEqual(r["different_zip_members"], [])

    def test_same_size_not_enough(self):
        self.b["cli"] = repro.digest(b"circle")
        self.b["archive"]["members"][MEMBER] = repro.digest(b"circle")
        r = repro.compare_pair(self.a, self.b)
        self.assertFalse(r["reproducible"])
        self.assertFalse(r["cli_bytes_equal"])
        self.assertEqual(r["different_zip_members"], [MEMBER])

    def test_equal_archive_members_not_same_distribution(self):
        self.b["archive"]["sha256"] = repro.digest(b"different ZIP layout")["sha256"]
        self.assertFalse(repro.compare_pair(self.a, self.b)["reproducible"])

    def test_image_rollover_means_inconclusive(self):
        self.b["build"]["image_version"] = "2"
        r = repro.compare_pair(self.a, self.b)
        self.assertTrue(r["cli_bytes_equal"])
        self.assertFalse(r["cli_comparable"])
        self.assertFalse(r["reproducible"])

    def test_compression_environment_reported_separately(self):
        self.b["archive"]["zlib"] = "1.3.3"
        r = repro.compare_pair(self.a, self.b)
        self.assertTrue(r["cli_comparable"])
        self.assertFalse(r["zip_comparable"])

    def test_wrong_candidate_or_digest_is_invalid(self):
        report = deepcopy(self.a)
        report["cli"]["sha256"] = "not-a-digest"
        with self.assertRaises(ValueError):
            repro.validate_record(report, "Linux-x64", "a", COMMIT)
        with self.assertRaises(ValueError):
            repro.validate_record(self.a, "Linux-x64", "b", COMMIT)
        with self.assertRaises(ValueError):
            repro.validate_record(self.a, "Linux-x64", "a", "c" * 40)

    def test_lane_receipt_binds_cli_to_platform_archive(self):
        for change in ("wrong_cli", "missing_cli", "wrong_name"):
            with self.subTest(change=change):
                report = deepcopy(self.a)
                if change == "wrong_cli":
                    report["cli"] = repro.digest(b"another executable")
                elif change == "missing_cli":
                    report["archive"]["members"] = {"unrelated": report["cli"]}
                else:
                    report["archive"]["name"] = "DUR-Next-2.1.4-Linux-x64.zip"
                with self.assertRaises(ValueError):
                    repro.validate_record(report, "Linux-x64", "a", COMMIT)

    def test_stable_archive_requires_the_explicit_stable_selector(self):
        report = deepcopy(self.a)
        folder = "DUR-Next-2.1.4-Linux-x64"
        report["archive"]["name"] = f"{folder}.zip"
        report["archive"]["members"] = {f"{folder}/dur-next": report["cli"]}
        repro.validate_record(report, "Linux-x64", "a", COMMIT, archive_version="2.1.4")
        with self.assertRaises(ValueError):
            repro.validate_record(report, "Linux-x64", "a", COMMIT)

    def test_aggregate_reports_missing_evidence(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            repro.write_json(folder / "repro214-Linux-x64-a-attempt-4/report.json", self.a)
            repro.write_json(folder / "repro214-Linux-x64-b-attempt-3/report.json", self.b)
            out = folder / "out.json"
            args = SimpleNamespace(variants=["Linux-x64"], input=folder, output=out,
                                   attempt=4, commit=COMMIT)
            self.assertEqual(repro.compare(args), 1)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertFalse(report["all_supported_hosts"])
            self.assertIn("lane b", report["hosts"][0]["incomplete_evidence"])


if __name__ == "__main__":
    unittest.main()
