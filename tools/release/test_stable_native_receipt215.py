"""Synthetic read-only API fixtures; not real GitHub Actions evidence."""
from copy import deepcopy
from io import BytesIO
import json
import unittest
from zipfile import ZipFile

import preflight214 as p
import repro214 as r
import stable_native214 as native
import stable_native_receipt215 as receipt
from stable_pipeline215 import target
import test_preflight214 as fixture


class TestAPI:
    def __init__(self):
        self.routes = {}
        self.archives = {}

    def json(self, route):
        return deepcopy(self.routes[route])

    def archive(self, ident, *, limit=p.MAX_JSON):
        raw = self.archives[ident]
        assert len(raw) <= limit
        return raw


class StableNativeReceipt(unittest.TestCase):
    def setUp(self):
        self.release = target("2.1.5")
        self.identity = {"repository": p.REPO, "version": self.release.version, "commit": "1"*40,
                         "tree": "2"*40, "normative_sha256": "3"*64}
        self.run_id = 5
        self.attempt = 2
        self.repo_id = 6
        self.api = TestAPI()
        self.base = f"runs/{self.run_id}/attempts/{self.attempt}"
        self.artifacts = f"runs/{self.run_id}/artifacts?per_page=100"
        self.api.routes[self.base] = {
            "id": self.run_id, "run_attempt": self.attempt, "head_sha": self.identity["commit"],
            "head_commit": {"tree_id": self.identity["tree"]}, "repository": {"id": self.repo_id, "full_name": p.REPO},
            "head_repository": {"id": self.repo_id}, "status": "completed", "conclusion": "success",
            "event": "push", "path": self.release.workflow("native") + "@release/2.1.5",
        }
        names = {f"Native smoke / {variant}": label for variant, label in receipt.LABELS.items()}
        names.update({receipt.IDENTIFY_JOB: "ubuntu-24.04", receipt.COMPARE_JOB: "ubuntu-24.04"})
        self.jobs = [{"id": i+10, "run_id": self.run_id, "head_sha": self.identity["commit"],
                      "status": "completed", "conclusion": "success", "name": name, "labels": [label]}
                     for i, (name, label) in enumerate(names.items())]
        self.api.routes[f"{self.base}/jobs?per_page=100"] = {"total_count": len(self.jobs), "jobs": self.jobs}

        self.assets = {}
        self.matrix = {"schema": 1, "kind": "stable-native-matrix-observations", "candidate": self.identity,
                       "hosts": {}, "actions_provenance_attested": False, "publish_allowed": False}
        self.native_metas = {}
        self.native_inputs = {}
        for variant in sorted(p.HOSTS):
            suffix = ".exe" if variant.startswith("Windows") else ""
            archive_name = self.release.asset_name(variant)
            prefix = archive_name[:-4]
            zip_bytes = fixture.Preflight.zip({f"{prefix}/{name}": b"synthetic only" for name in (
                "dur" + suffix, "dur-next" + suffix, "README-RU.md", "LICENSE.txt")})
            asset = self.release.inspect_zip(zip_bytes, variant)
            self.assets[variant] = asset
            host = r.VARIANTS[variant]
            observation = {"schema": 1, "kind": "stable-native-host-observation", "candidate": self.identity,
                           "variant": variant, "host": host, "compiler_version": self.release.compiler_version,
                           "rustc": f"release: {r.PIN}\nhost: {host}", "asset": asset,
                           "checks": dict.fromkeys(native.CHECKS, True), "fresh_source_export": True,
                           "fresh_build_directory": True, "actions_provenance_attested": False, "publish_allowed": False}
            raw = json.dumps(observation).encode("utf-8")
            self.matrix["hosts"][variant] = {"zip_sha256": asset["sha256"], "observation_sha256": p.digest(raw)}
            files = {receipt.OBSERVATION_FILE: raw, archive_name: zip_bytes}
            self.native_inputs[variant] = files
            self.native_metas[variant] = self.artifact(f"stable-native-{variant}-attempt-{self.attempt}", files)
        self.aggregate_meta = self.artifact(f"native-matrix-observations-attempt-{self.attempt}",
                                            {receipt.MATRIX_FILE: json.dumps(self.matrix).encode()})

    def put(self, meta, files):
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            for name, raw in files.items():
                archive.writestr(name, raw)
        raw = stream.getvalue()
        meta.update(digest="sha256:" + p.digest(raw), size_in_bytes=len(raw))
        self.api.archives[meta["id"]] = raw

    def artifact(self, name, files):
        index = self.api.routes.setdefault(self.artifacts, {"total_count": 0, "artifacts": []})
        ident = 20 + index["total_count"]
        meta = {"id": ident, "name": name, "expired": False, "workflow_run": {
            "id": self.run_id, "head_sha": self.identity["commit"],
            "repository_id": self.repo_id, "head_repository_id": self.repo_id}}
        self.put(meta, files)
        index["artifacts"].append(meta)
        index["total_count"] += 1
        return meta

    def native_receipt(self):
        return receipt.finalize(self.api, self.identity, self.run_id, self.attempt)

    def test_exact_native_receipt_matches_215_preflight(self):
        report = self.native_receipt()
        p.check_native(report, self.identity, self.assets, version="2.1.5")
        self.assertEqual(report["actions"]["artifact_id"], self.aggregate_meta["id"])
        self.assertFalse(report["publish_allowed"])

    def test_stale_workflow_mismatched_host_and_duplicate_id_are_rejected(self):
        metadata = self.api.routes[self.base]
        old = metadata["path"]
        metadata["path"] = ".github/workflows/2.1.4-stable-native.yml"
        with self.assertRaisesRegex(ValueError, "exact stable-native"):
            self.native_receipt()
        metadata["path"] = old
        self.jobs[0]["labels"].append("self-hosted")
        with self.assertRaisesRegex(ValueError, "specified hosted runner"):
            self.native_receipt()
        self.jobs[0]["labels"].remove("self-hosted")
        self.jobs[0]["id"] = self.jobs[1]["id"]
        with self.assertRaisesRegex(ValueError, "unrelated attempt job"):
            self.native_receipt()

    def test_rejects_replaced_zip_even_if_outer_metadata_matches(self):
        files = self.native_inputs["Linux-x64"]
        name = self.release.asset_name("Linux-x64")
        files[name] += b"changed"
        self.put(self.native_metas["Linux-x64"], files)
        with self.assertRaisesRegex(ValueError, "actual ZIP bytes"):
            self.native_receipt()

    def test_rejects_mutated_summary_even_if_outer_metadata_matches(self):
        self.matrix["hosts"]["Linux-x64"]["zip_sha256"] = "0"*64
        self.put(self.aggregate_meta, {receipt.MATRIX_FILE: json.dumps(self.matrix).encode()})
        with self.assertRaisesRegex(ValueError, "disagrees with"):
            self.native_receipt()


if __name__ == "__main__":
    unittest.main()
