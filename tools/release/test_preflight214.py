"""Synthetic full fixtures are policy tests; they are not DUR stable evidence."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import tempfile
import stat
import subprocess
import sys
from types import SimpleNamespace
import unittest
from zipfile import ZipFile, ZipInfo

import preflight214 as p
from stability import CANDIDATES, Invalid


class Preflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        p.git(self.repo, "init", "-q")
        record = {"path": "check.md", "sha256": p.digest(b"synthetic evidence")}
        self.write(self.repo / "docs/check.md", b"synthetic evidence")
        self.gates = [{"id": name, "status": "verified", "reason": "synthetic gate fixture", "evidence": [record]}
                      for name in CANDIDATES[p.VERSION][1]]
        self.normative = {"schema": 1, "version": p.VERSION,
                          "rules": {"DUR-TEST-1": ["check-accept", "check-reject", "native-run", "host-runtime"]}}
        self.write(self.repo / p.GATES, {"schema_version": 1, "target": p.VERSION, "gates": self.gates})
        self.write(self.repo / p.NORMATIVE, self.normative)
        p.git(self.repo, "add", ".")
        p.git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.test",
              "commit", "-qm", "policy fixture")
        self.commit = p.git(self.repo, "rev-parse", "HEAD").decode().strip()
        self.tree = p.git(self.repo, "rev-parse", "HEAD^{tree}").decode().strip()
        self.identity = {"repository": p.REPO, "version": p.VERSION, "commit": self.commit, "tree": self.tree,
                         "normative_sha256": p.digest((self.repo / p.NORMATIVE).read_bytes())}
        self.assets = {}
        self.asset_refs = {}
        self.repro_hosts = []
        self.native_hosts = {}
        for index, variant in enumerate(sorted(p.HOSTS)):
            prefix = f"DUR-Next-{p.VERSION}-{variant}"
            suffix = ".exe" if variant.startswith("Windows") else ""
            raw = self.zip({f"{prefix}/{name}": b"synthetic, never execute"
                            for name in ("README-RU.md", "LICENSE.txt", "dur-next" + suffix, "dur" + suffix)})
            self.asset_refs[variant] = self.write(self.bundle / f"{prefix}.zip", raw)
            asset = p.verify_asset(raw, variant)
            self.assets[variant] = asset
            self.native_hosts[variant] = {
                "variant": variant, "compiler_version": p.CLI_VERSION, "clean_runner": True, "job_id": index + 10,
                "host": p.repro214.VARIANTS[variant], "asset": asset,
                "checks": dict.fromkeys(("compiler-tests", "host-library-tests", "fresh-install", "extract-zip",
                                         "toolchain-free-check", "native-example-run", "legacy-bytecode-roundtrip"), True),
            }
            build = {"rustc": f"release: {p.repro214.PIN}\nhost: {p.repro214.VARIANTS[variant]}", "image": "fixture"}
            archive = {k: v for k, v in asset.items() if k != "cli"}
            archive.update(python="fixture", zlib="fixture")
            initial = {"schema": 1, "profile": p.repro214.PROFILE, "variant": variant, "commit": self.commit,
                       "tree": self.tree, "source_date_epoch": "100", "cli": asset["cli"], "build": build,
                       "archive": archive}
            self.repro_hosts.append({"variant": variant,
                                     "lanes": [dict(deepcopy(initial), lane=k, job_id=100+index*2+j)
                                               for j, k in enumerate(("a", "b"))]})
        self.spec = self.report("specification", "spec", {
            "compiler_version": p.CLI_VERSION, "complete": True, "host_runtime": True,
            "normative_sha256": self.identity["normative_sha256"],
            "results": [{"id": op, "rule": rule, "operation": op, "passed": True}
                        for rule, ops in self.normative["rules"].items() for op in ops]})
        self.native = self.report("native", "native", {"hosts": self.native_hosts})
        self.repro = self.report("reproducibility", "repro", {"aggregate": {
            "profile": p.repro214.PROFILE, "commit": self.commit, "all_supported_hosts": True,
            "reproducible": True, "hosts": self.repro_hosts}})
        self.review_update = {}

    def write(self, file, value):
        file.parent.mkdir(parents=True, exist_ok=True)
        data = value if type(value) is bytes else json.dumps(value, sort_keys=True).encode()
        file.write_bytes(data)
        return {"sha256": p.digest(data), "path": file.name}

    def report(self, kind, workflow, details):
        return {"schema": 1, "kind": kind, "candidate": self.identity, **details,
                "actions": {"repository": p.REPO, "workflow": f".github/workflows/2.1.4-stable-{workflow}.yml",
                            "head_sha": self.commit, "run_id": 121, "attempt": 1,
                            "artifact_id": 3, "conclusion": "success"}}

    @staticmethod
    def zip(files, *, mode_overrides=None):
        target = BytesIO()
        with ZipFile(target, "w") as z:
            for name, value in files.items():
                entry = ZipInfo(name)
                entry.create_system = 3
                basename = name.rsplit("/", 1)[-1]
                default = 0o755 if basename in {"dur", "dur-next", "dur.exe", "dur-next.exe"} else 0o644
                mode = (mode_overrides or {}).get(name, default)
                entry.external_attr = (stat.S_IFREG | mode) << 16
                z.writestr(entry, value)
        return target.getvalue()

    def args(self):
        reports = {key: self.write(self.bundle / f"{key}.json", obj) for key, obj in
                   (("native", self.native), ("specification", self.spec), ("reproducibility", self.repro))}
        review = self.report("review", "review", {
            "decision": "passed", "unresolved_blockers": [], "reviewer": "fixture, not an actual review",
            "reports": {k: v["sha256"] for k, v in reports.items()},
            "gates": {gate["id"]: [r["sha256"] for r in gate["evidence"]] for gate in self.gates},
            "assets": {variant: asset["sha256"] for variant, asset in self.assets.items()},
            **self.review_update,
        })
        reports["review"] = self.write(self.bundle / "review.json", review)
        path = self.bundle / "bundle.json"
        manifest = self.write(path, {"schema": 1, "candidate": self.identity, "reports": reports,
                                     "assets": self.asset_refs})
        return SimpleNamespace(repo=self.repo, bundle=path, expected_bundle_sha256=manifest["sha256"],
                               commit=self.commit, tree=self.tree)

    def propose(self, evidence):
        return subprocess.run(
            [sys.executable, "-B", str(Path(__file__).with_name("prepare214.py")),
             "--repo", str(self.repo), "--commit", self.commit, "--tree", self.tree,
             "--evidence-dir", str(evidence)],
            capture_output=True, check=False, timeout=30,
        )

    def test_proposal_bytes_are_repeatable_but_are_not_protected_approval(self):
        args = self.args()
        first = self.propose(self.bundle)
        second = self.propose(self.bundle)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        event = json.loads(first.stderr)
        self.assertFalse(event["publish_allowed"])
        self.assertTrue(event["protected_approval_required"])
        self.assertEqual(event["proposal_sha256"], p.digest(first.stdout))
        args.bundle.write_bytes(first.stdout)
        with self.assertRaisesRegex(Invalid, "independently reviewed digest"):
            p.verify(args)

    def test_proposal_fails_closed_for_dev_evidence_and_creates_no_stdout(self):
        self.spec["compiler_version"] = p.CLI_VERSION + "-dev"
        self.args()
        result = self.propose(self.bundle)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(result.stdout)
        self.assertFalse(json.loads(result.stderr)["publish_allowed"])

    def test_proposal_checks_exact_tracked_gates_before_reading_input(self):
        self.gates[0].update(status="blocked", evidence=[])
        self.write(self.repo / p.GATES, {"schema_version": 1, "target": p.VERSION, "gates": self.gates})
        p.git(self.repo, "add", ".")
        p.git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.test",
              "commit", "-qm", "blocked policy fixture")
        self.commit = p.git(self.repo, "rev-parse", "HEAD").decode().strip()
        self.tree = p.git(self.repo, "rev-parse", "HEAD^{tree}").decode().strip()
        result = self.propose(self.root / "not-present")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(result.stdout)
        self.assertEqual(json.loads(result.stderr)["blocked"], [self.gates[0]["id"]])

    def test_exact_fully_reviewed_fixture_only_opens_manual_review(self):
        result = p.verify(self.args())
        self.assertTrue(result["eligible_for_manual_review"])
        self.assertFalse(result["publish_allowed"])

    def test_mutable_worktree_not_used(self):
        (self.repo / p.GATES).write_text("mutable junk", encoding="utf-8")
        self.assertTrue(p.verify(self.args())["eligible_for_manual_review"])

    def test_wrong_commit_or_tree(self):
        args = self.args()
        args.tree = "0" * 40
        with self.assertRaisesRegex(Invalid, "tree mismatch"):
            p.verify(args)
        args.tree = self.tree
        args.commit = "HEAD"
        with self.assertRaisesRegex(Invalid, "exact 40"):
            p.verify(args)

    def test_dev_version_and_missing_runtime_rejected(self):
        for version, runtime in ((p.CLI_VERSION + "-dev", True), (p.CLI_VERSION, False)):
            self.spec.update(compiler_version=version, host_runtime=runtime)
            with self.assertRaisesRegex(Invalid, "complete host runtime"):
                p.verify(self.args())

    def test_partial_or_failed_normative_cases_rejected(self):
        missed = self.spec["results"].pop()
        with self.assertRaisesRegex(Invalid, "not every normative"):
            p.verify(self.args())
        self.spec["results"].append(dict(missed, passed=False))
        with self.assertRaisesRegex(Invalid, "failed specification"):
            p.verify(self.args())

    def test_clean_native_wrong_version_fails(self):
        self.native["hosts"]["Linux-x64"]["compiler_version"] += "-dev"
        with self.assertRaisesRegex(Invalid, "stable native"):
            p.verify(self.args())

    def test_less_than_four_native_hosts_rejected(self):
        self.native["hosts"].pop("Windows-x64")
        with self.assertRaisesRegex(Invalid, "native host matrix"):
            p.verify(self.args())

    def test_stale_actions_claim_rejected(self):
        self.spec["actions"]["head_sha"] = "0" * 40
        with self.assertRaisesRegex(Invalid, "Actions receipt"):
            p.verify(self.args())

    def test_repro_summary_success_cannot_hide_lane_mismatch(self):
        self.repro["aggregate"]["hosts"][0]["lanes"][1]["build"]["image"] = "another runner image"
        with self.assertRaisesRegex(Invalid, "mismatched independent"):
            p.verify(self.args())

    def test_repro_cannot_count_one_job_twice(self):
        a, b = self.repro["aggregate"]["hosts"][0]["lanes"]
        b["job_id"] = a["job_id"]
        with self.assertRaisesRegex(Invalid, "distinct job IDs"):
            p.verify(self.args())

    def test_rebuilt_not_the_exact_tested_asset(self):
        row = self.repro["aggregate"]["hosts"][0]["lanes"][0]
        row["archive"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(Invalid, "did not match independently"):
            p.verify(self.args())

    def test_review_unresolved_or_stale_rejected(self):
        self.review_update = {"unresolved_blockers":["known blocker"]}
        with self.assertRaisesRegex(Invalid, "reviewer disposition"):
            p.verify(self.args())
        self.review_update = {"reports": {}}
        with self.assertRaisesRegex(Invalid, "review did not cover"):
            p.verify(self.args())

    def test_bundle_and_report_changes_rejected(self):
        args = self.args()
        args.expected_bundle_sha256 = "0" * 64
        with self.assertRaisesRegex(Invalid, "independently reviewed digest"):
            p.verify(args)
        args = self.args()
        (self.bundle / "specification.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(Invalid, "changed evidence"):
            p.verify(args)

    def test_zip_must_contain_both_native_tools(self):
        for variant in ("Linux-x64", "Windows-x64"):
            root = f"DUR-Next-{p.VERSION}-{variant}"
            suffix = ".exe" if variant.startswith("Windows") else ""
            names = ("README-RU.md", "LICENSE.txt", "dur-next" + suffix, "dur" + suffix)
            for missing in names[-2:]:
                with self.subTest(variant=variant, missing=missing):
                    files = {f"{root}/{n}": b"fixture" for n in names if n != missing}
                    with self.assertRaisesRegex(Invalid, "missing or empty native binary"):
                        p.verify_asset(self.zip(files), variant)
                    files[f"{root}/{missing}"] = b""
                    with self.assertRaisesRegex(Invalid, "missing or empty native binary"):
                        p.verify_asset(self.zip(files), variant)

    def test_both_posix_tools_must_be_executable(self):
        for variant in ("Linux-x64", "macOS-arm64", "macOS-x64"):
            root = f"DUR-Next-{p.VERSION}-{variant}"
            files = {f"{root}/{n}": b"fixture" for n in ("README-RU.md", "LICENSE.txt", "dur-next", "dur")}
            for tool in ("dur", "dur-next"):
                with self.subTest(variant=variant, tool=tool):
                    with self.assertRaisesRegex(Invalid, "POSIX executable mode 0755"):
                        p.verify_asset(self.zip(files, mode_overrides={f"{root}/{tool}": 0o644}), variant)

    def test_native_receipt_requires_legacy_bytecode_roundtrip(self):
        self.native["hosts"]["Linux-x64"]["checks"].pop("legacy-bytecode-roundtrip")
        with self.assertRaisesRegex(Invalid, "native smoke tests"):
            p.verify(self.args())

    def test_zip_lexical_traversal_and_development_name_rejected(self):
        for name in ("../escape", f"DUR-Next-{p.VERSION}-dev-Linux-x64/dur-next"):
            with self.assertRaises(Invalid):
                p.verify_asset(self.zip({name: b"bad"}), "Linux-x64")


if __name__ == "__main__":
    unittest.main()
