"""Clean synthetic policy fixtures, not a 2.1.4 release or Actions run."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import preflight214 as p
import repro214 as r
import stable_repro214 as s
import stable_repro_receipt214 as receipt
import test_preflight214 as fixtures


class FakeGitHub:
    def __init__(self):
        self.routes = {}
        self.archives = {}

    def json(self, route):
        return deepcopy(self.routes[route])

    def archive(self, ident):
        return self.archives[ident]


class ReproEvidence(unittest.TestCase):
    def setUp(self):
        self.identity = {"repository": p.REPO, "version": p.VERSION, "commit": "1"*40,
                         "tree": "2"*40, "normative_sha256": "3"*64}
        self.commit = self.identity["commit"]
        self.epoch = "100"
        self.run_id = 5
        self.attempt = 2
        self.repo_id = 6
        self.api = FakeGitHub()
        self.base = f"runs/{self.run_id}/attempts/{self.attempt}"
        self.artifacts = f"runs/{self.run_id}/artifacts?per_page=100"
        self.api.routes[self.base] = {
            "id": self.run_id, "run_attempt": self.attempt, "head_sha": self.commit,
            "head_commit": {"tree_id": self.identity["tree"]}, "repository": {"id": self.repo_id, "full_name": p.REPO},
            "head_repository": {"id": self.repo_id}, "status": "completed", "conclusion": "success",
            "event": "push", "path": s.WORKFLOW + "@release/2.1.4",
        }
        names = [s.job_name(*pair) for pair in s.PAIRS] + [s.IDENTIFY_JOB, s.COMPARE_JOB]
        self.jobs = [{"id": i+10, "run_id": self.run_id, "head_sha": self.commit,
                      "status": "completed", "conclusion": "success", "name": name} for i, name in enumerate(names)]
        self.api.routes[self.base + "/jobs?per_page=100"] = {"total_count": len(self.jobs), "jobs": self.jobs}
        self.assets = {}
        self.records = {}
        for variant, lane in s.PAIRS:
            suffix = ".exe" if variant.startswith("Windows") else ""
            prefix = f"DUR-Next-{p.VERSION}-{variant}"
            zip_bytes = fixtures.Preflight.zip({f"{prefix}/{name}": b"synthetic only" for name in (
                "dur" + suffix, "dur-next" + suffix, "README-RU.md", "LICENSE.txt")})
            asset = p.verify_asset(zip_bytes, variant)
            self.assets[variant] = asset
            observation = {"schema": 1, "kind": "stable-repro-lane-observation", "profile": r.PROFILE,
                           "variant": variant, "lane": lane, "commit": self.commit, "tree": self.identity["tree"],
                           "source_date_epoch": self.epoch, "candidate": self.identity, "attempt": self.attempt,
                           "compiler_version": p.CLI_VERSION, "publish_allowed": False,
                           "build": {"rustc": f"release: {r.PIN}\nhost: {r.VARIANTS[variant]}",
                                     "cargo": f"cargo {r.PIN} fixture", "linker_environment": {"cc": "fixture"},
                                     "image_os": "fixture", "image_version": "fixture"},
                           "archive": {**{k: asset[k] for k in ("name", "size", "sha256", "members")},
                                       "python": "fixture", "zlib": "fixture"}, "cli": asset["cli"]}
            self.records[variant, lane] = observation
            self.artifact(s.lane_name(variant, lane, self.attempt), s.LANE_FILE, observation)
        self.combined = s.aggregate(self.records, self.identity, self.epoch, self.attempt)
        self.matrix_meta = self.artifact(s.aggregate_name(self.attempt), s.MATRIX_FILE, self.combined)

    def put(self, meta, member, doc):
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr(member, json.dumps(doc))
        raw = stream.getvalue()
        meta.update(digest="sha256:" + p.digest(raw), size_in_bytes=len(raw))
        self.api.archives[meta["id"]] = raw

    def artifact(self, name, member, doc):
        index = self.api.routes.setdefault(self.artifacts, {"total_count": 0, "artifacts": []})
        ident = 20 + index["total_count"]
        meta = {"id": ident, "name": name, "expired": False, "workflow_run": {
            "id": self.run_id, "head_sha": self.commit,
            "repository_id": self.repo_id, "head_repository_id": self.repo_id}}
        self.put(meta, member, doc)
        index["artifacts"].append(meta)
        index["total_count"] += 1
        return meta

    def make_receipt(self):
        return receipt.finalize(self.api, self.identity, self.epoch, self.run_id, self.attempt)

    def test_receipt_matches_preflight_contract_without_publishing(self):
        result = self.make_receipt()
        p.check_reproducibility(result, self.identity, self.assets)
        self.assertEqual(self.matrix_meta["id"], result["actions"]["artifact_id"])
        self.assertEqual(result["actions"]["workflow"], s.WORKFLOW)
        self.assertFalse(result["publish_allowed"])
        self.assertEqual(len(result["aggregate"]["hosts"]), 4)

    def test_successful_dev_run_and_other_source_tree_rejected(self):
        run = self.api.routes[self.base]
        run["path"] = ".github/workflows/2.1.4-reproducibility.yml"
        with self.assertRaisesRegex(ValueError, "exact stable-repro"):
            self.make_receipt()
        run["path"] = s.WORKFLOW
        run["head_commit"]["tree_id"] = "0"*40
        with self.assertRaisesRegex(ValueError, "exact stable-repro"):
            self.make_receipt()

    def test_requires_completed_jobs_real_ids_and_exact_attempt(self):
        job = self.jobs[0]
        job["status"] = "in_progress"
        with self.assertRaisesRegex(ValueError, "unrelated attempt job"):
            self.make_receipt()
        job["status"] = "completed"
        job["id"] = self.jobs[1]["id"]
        with self.assertRaisesRegex(ValueError, "unrelated attempt job"):
            self.make_receipt()
        self.api.routes[self.base]["run_attempt"] = 1
        with self.assertRaisesRegex(ValueError, "exact stable-repro"):
            self.make_receipt()

    def test_bad_archive_bytes_and_fake_summary_rejected(self):
        original = self.api.archives[self.matrix_meta["id"]]
        self.api.archives[self.matrix_meta["id"]] = original + b"changed"
        with self.assertRaisesRegex(ValueError, "GitHub digest"):
            self.make_receipt()
        fake = dict(self.combined, reproducible=False)
        self.put(self.matrix_meta, s.MATRIX_FILE, fake)
        with self.assertRaisesRegex(ValueError, "disagrees with"):
            self.make_receipt()

    def test_mismatch_and_dev_version_rejected_before_receipt(self):
        record = self.records["Linux-x64", "b"]
        record["archive"]["sha256"] = "f"*64
        with self.assertRaisesRegex(ValueError, "ZIP bytes differ"):
            s.aggregate(self.records, self.identity, self.epoch, self.attempt)
        record["compiler_version"] += "-dev"
        with self.assertRaisesRegex(ValueError, "non-stable lane"):
            s.aggregate(self.records, self.identity, self.epoch, self.attempt)

    def test_local_collection_requires_all_eight_current_lane_files(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for pair, row in self.records.items():
                r.write_json(root / s.lane_name(*pair, self.attempt) / s.LANE_FILE, row)
            records = s.local_lanes(root, self.attempt)
            self.assertEqual(s.aggregate(records, self.identity, self.epoch, self.attempt), self.combined)
            with self.assertRaisesRegex(ValueError, "stale"):
                s.local_lanes(root, self.attempt - 1)

    def test_clean_lane_reuses_stable_builder_and_records_only_its_observed_digest(self):
        args = SimpleNamespace(variant="Linux-x64", lane="a", attempt=self.attempt, commit=self.commit,
                               tree=self.identity["tree"], repo=Path("."))
        with tempfile.TemporaryDirectory() as name, \
             patch.object(s.native, "build", return_value={"candidate": self.identity, "compiler_version": p.CLI_VERSION,
                          "rustc": self.records["Linux-x64", "a"]["build"]["rustc"], "asset": self.assets["Linux-x64"]}) as native, \
             patch.object(s.r, "cmd", side_effect=["/synthetic/cargo", f"cargo {r.PIN} fixture"]), \
             patch.object(s.r, "platform_tooling", return_value={"cc": "fixture"}):
            args.output = Path(name) / "lane.json"
            s.build(args, self.identity, self.epoch)
            actual = p.parse(args.output.read_bytes())
            self.assertEqual(actual["archive"]["sha256"], self.assets["Linux-x64"]["sha256"])
            self.assertEqual(actual["candidate"], self.identity)
            self.assertFalse(actual["publish_allowed"])
            native.assert_called_once()


if __name__ == "__main__":
    unittest.main()
