"""Synthetic delivery fixtures only. No protected reviewer or real Actions run is simulated as approval."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import preflight214 as p
import preflight215 as policy
import prepare215 as release
import repro214 as r
import stable_native214 as native
import stable_native_receipt215 as native_receipt
import stable_spec215 as spec
import stability
import test_preflight214 as fixtures
import test_stable_native_receipt215 as native_fixtures
import test_stable_spec215 as spec_fixtures


class DeliveryFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "source"
        self.native = self.root / "retained"
        self.reports = self.root / "reviews"
        self.output = self.root / "delivered"
        for path in (self.repo, self.native, self.reports):
            path.mkdir()
        p.git(self.repo, "init", "-q")
        raw_evidence = b"synthetic release delivery fixture, not an actual finding"
        self.write(self.repo / "docs/test-evidence.md", raw_evidence)
        self.evidence_hash = p.digest(raw_evidence)
        evidence = {"path": "test-evidence.md", "sha256": self.evidence_hash}
        self.gates = [{"id": name, "status": "verified", "reason": "synthetic fixture only",
                       "evidence": [evidence]} for name in stability.CANDIDATES[policy.VERSION][1]]
        self.inventory_path = self.repo / policy.GATES
        self.inventory()
        self.write(self.repo / spec.NORMATIVE, spec_fixtures.NORMATIVE)
        self.write(self.repo / spec.FIXTURES, spec_fixtures.CASES)
        self.git_commit()
        identity, _, info = spec.tracked(self.repo, self.commit, self.tree)
        self.identity = identity

        assets = {}
        native_hosts = {}
        repro_hosts = []
        profile = r.profile_for_archive(policy.VERSION)
        for i, (variant, filename) in enumerate(release.ASSET_NAMES.items()):
            prefix = filename[:-4]
            suffix = ".exe" if variant.startswith("Windows") else ""
            raw = fixtures.Preflight.zip({f"{prefix}/{name}": b"synthetic package, never run" for name in
                                          ("dur"+suffix, "dur-next"+suffix, "README-RU.md", "LICENSE.txt")})
            self.write(self.native / filename, raw)
            asset = p.verify_asset(raw, variant, version=policy.VERSION)
            assets[variant] = asset
            native_hosts[variant] = {"variant": variant, "job_id": i+10, "host": r.VARIANTS[variant],
                                     "compiler_version": spec.CLI_VERSION, "clean_runner": True,
                                     "checks": dict.fromkeys(native.CHECKS, True), "asset": asset}
            archive = {k: asset[k] for k in ("name", "size", "sha256", "members")}
            archive.update(python="fixture", zlib="fixture")
            initial = {"schema": 1, "profile": profile, "variant": variant,
                       "commit": self.commit, "tree": self.tree, "source_date_epoch": "100", "cli": asset["cli"],
                       "archive": archive, "build": {"rustc": f"release: {r.PIN}\nhost: {r.VARIANTS[variant]}"}}
            repro_hosts.append({"variant": variant, "lanes": [
                dict(initial, lane=lane, job_id=100+i*2+j) for j, lane in enumerate(("a", "b"))]})
        spec_doc = spec_fixtures.StableSpecTests.observation(identity, info)
        for transient in ("attempt", "actions_provenance_attested"):
            del spec_doc[transient]
        spec_doc.update(kind="specification", job_id=55, actions=self.actions("spec"))
        spec_hash = self.write(self.reports / "specification.json", spec_doc)
        native_hash = self.write(self.native / "native.json", self.report("native", "native", hosts=native_hosts))
        repro_hash = self.write(self.reports / "reproducibility.json",
                                self.report("reproducibility", "repro", aggregate={
                                    "profile": profile, "commit": self.commit, "all_supported_hosts": True,
                                    "reproducible": True, "hosts": repro_hosts}))
        self.review = {"schema": 1, "kind": "review", "candidate": identity,
                       "decision": "passed", "unresolved_blockers": [],
                       "reviewer": "Synthetic fixture only; not independent protected review",
                       "reports": {"specification": spec_hash, "native": native_hash, "reproducibility": repro_hash},
                       "assets": {variant: asset["sha256"] for variant, asset in assets.items()},
                       "gates": {gate["id"]: [self.evidence_hash] for gate in self.gates}}
        self.write(self.reports / "review.json", self.review)

    @staticmethod
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = value if type(value) is bytes else release.canonical(value)
        path.write_bytes(raw)
        return p.digest(raw)

    def actions(self, suffix):
        return {"repository": p.REPO, "workflow": release.RELEASE.workflow(suffix),
                "head_sha": self.commit, "run_id": 25, "attempt": 2, "artifact_id": 26, "conclusion": "success"}

    def report(self, kind, suffix, **fields):
        return {"schema": 1, "kind": kind, "candidate": self.identity, "actions": self.actions(suffix), **fields}

    def inventory(self):
        self.write(self.inventory_path, {"schema_version": 1, "target": policy.VERSION, "gates": self.gates})

    def git_commit(self):
        p.git(self.repo, "add", ".")
        p.git(self.repo, "-c", "user.name=Test fixture", "-c", "user.email=fixture@example.invalid",
              "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "test fixture")
        self.commit = p.git(self.repo, "rev-parse", "HEAD").decode().strip()
        self.tree = p.git(self.repo, "rev-parse", "HEAD^{tree}").decode().strip()

    def args(self):
        return SimpleNamespace(repo=self.repo, commit=self.commit, tree=self.tree, native_dir=self.native,
                               reports_dir=self.reports, output_dir=self.output)

    def checked(self, digest):
        return release.verify(SimpleNamespace(repo=self.repo, commit=self.commit, tree=self.tree,
                                              input_dir=self.output, expected_bundle_sha256=digest))

    def test_exact_repeatable_proposal_validates_only_under_expected_digest(self):
        code, result = release.assemble(self.args())
        self.assertEqual(code, 0)
        self.assertTrue(result["protected_approval_required"])
        self.assertFalse(result["publish_allowed"])
        first = (self.output / release.BUNDLE).read_bytes()
        checks = (self.output / release.SUMS).read_bytes()
        with self.assertRaisesRegex(ValueError, "independently reviewed digest"):
            self.checked("0"*64)
        code, verified = self.checked(result["proposal_sha256"])
        self.assertEqual(code, 0)
        self.assertTrue(verified["eligible_for_manual_review"])
        self.assertFalse(verified["publish_allowed"])
        self.output = self.root / "repeated"
        self.assertEqual(release.assemble(self.args())[1]["proposal_sha256"], p.digest(first))
        self.assertEqual((self.output / release.SUMS).read_bytes(), checks)

    def test_review_is_required_and_no_mutated_inputs_are_retained(self):
        self.review["assets"]["Linux-x64"] = "0"*64
        self.write(self.reports / "review.json", self.review)
        with self.assertRaisesRegex(ValueError, "reviewed different asset bytes"):
            release.assemble(self.args())
        self.assertFalse(self.output.exists())

    def test_checksum_file_or_inventory_mutation_invalidates_verified_proposal(self):
        _, result = release.assemble(self.args())
        (self.output / release.SUMS).write_bytes(b"synthetic corrupt\n")
        with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
            self.checked(result["proposal_sha256"])
        (self.output / "extra").write_bytes(b"unexplained")
        with self.assertRaisesRegex(ValueError, "unexpected release evidence"):
            self.checked(result["proposal_sha256"])

    def test_blocker_precedes_reading_missing_inputs(self):
        self.gates[0].update(status="blocked", evidence=[])
        self.inventory()
        self.git_commit()
        args = self.args()
        args.native_dir = self.root / "absent"
        code, result = release.assemble(args)
        self.assertEqual(code, 1)
        self.assertEqual(result["blocked"], [self.gates[0]["id"]])
        self.assertFalse(self.output.exists())

    def test_existing_destination_cannot_be_overwritten(self):
        self.output.mkdir()
        sentinel = self.output / "sentinel"
        sentinel.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "output directory must be new"):
            release.assemble(self.args())
        self.assertEqual(sentinel.read_bytes(), b"keep")


class NativeRetention(unittest.TestCase):
    def test_retains_exact_nested_zips_and_fails_closed_on_invalid_combined_report(self):
        fake = native_fixtures.StableNativeReceipt()
        fake.setUp()
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            destination = root / "accepted"
            doc = native_receipt.collect(fake.api, fake.identity, fake.run_id, fake.attempt, destination)
            self.assertFalse(doc["publish_allowed"])
            for variant, values in fake.native_inputs.items():
                filename = fake.release.asset_name(variant)
                self.assertEqual((destination / filename).read_bytes(), values[filename])
            self.assertEqual(p.parse((destination / "native.json").read_bytes()), doc)
            fake.matrix["hosts"]["Linux-x64"]["zip_sha256"] = "0"*64
            fake.put(fake.aggregate_meta, {native_receipt.MATRIX_FILE: release.canonical(fake.matrix)})
            rejected = root / "rejected"
            with self.assertRaisesRegex(ValueError, "disagrees with"):
                native_receipt.collect(fake.api, fake.identity, fake.run_id, fake.attempt, rejected)
            self.assertFalse(rejected.exists())
            self.assertEqual(set(root.iterdir()), {destination})


if __name__ == "__main__":
    unittest.main()
