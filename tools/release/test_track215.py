"""Fixture-only tests for a metadata tracker; these are not actual Actions runs."""
from copy import deepcopy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import preflight214 as p
import preflight215 as policy
import stability
import track215 as tracker


KINDS = ("specification", "native", "reproducibility")
IDENTITY = {"repository": p.REPO, "version": policy.VERSION, "commit": "1"*40, "tree": "2"*40}


class FakeActions:
    def __init__(self):
        self.routes = {}
        self.reads = []

    def json(self, route):
        self.reads.append(route)
        if route not in self.routes:
            raise ValueError("unavailable Actions API fixture")
        return deepcopy(self.routes[route])


def candidate_run(kind, run_id=100, number=3, attempt=2):
    return {"id": run_id, "run_number": number, "run_attempt": attempt, "head_sha": IDENTITY["commit"],
            "head_commit": {"tree_id": IDENTITY["tree"]}, "repository": {"id": 95, "full_name": p.REPO},
            "head_repository": {"id": 95}, "status": "completed", "conclusion": "success",
            "event": "push", "path": tracker.workflow_path(kind) + "@release/2.1.5", "head_branch": tracker.BRANCH}


def fixture_api(kind):
    api = FakeActions()
    run = candidate_run(kind)
    route = tracker.run_route(IDENTITY["commit"])
    api.routes[route] = {"total_count": 1, "workflow_runs": [run]}
    base = f"runs/{run['id']}/attempts/{run['run_attempt']}"
    api.routes[base] = deepcopy(run)
    jobs = [{"id": i+10, "run_id": run["id"], "name": name, "head_sha": run["head_sha"],
             "status": "completed", "conclusion": "success"} for i, name in enumerate(sorted(tracker.job_names(kind)))]
    api.routes[base + "/jobs?per_page=100"] = {"total_count": len(jobs), "jobs": jobs}
    artifacts = [{"id": i+200, "name": name, "size_in_bytes": 64, "digest": "sha256:" + "3"*64,
                  "expired": False, "workflow_run": {"id": run["id"], "head_sha": run["head_sha"],
                         "repository_id": 95, "head_repository_id": 95}}
                 for i, name in enumerate(sorted(tracker.artifact_names(kind, run["run_attempt"])))]
    api.routes[f"runs/{run['id']}/artifacts?per_page=100"] = {"total_count": len(artifacts), "artifacts": artifacts}
    return api, route, base


class Tracker215(unittest.TestCase):
    def test_exact_metadata_for_all_workflows_still_does_not_verify_receipts(self):
        for kind, expected in zip(KINDS, (1, 5, 9)):
            with self.subTest(kind=kind):
                api, route, base = fixture_api(kind)
                result = tracker.workflow_status(api, IDENTITY, kind)
                self.assertEqual(result["status"], "artifacts_listed")
                self.assertEqual(len(result["artifacts"]), expected)
                self.assertTrue(all(x["sha256"] == "3"*64 for x in result["artifacts"].values()))
                self.assertEqual(api.reads, [route, base, base + "/jobs?per_page=100", "runs/100/artifacts?per_page=100"])
                self.assertFalse(result["artifact_bytes_verified"])
                self.assertFalse(result["receipt_verified"])

    def test_rejects_unrelated_runs_from_same_repository(self):
        for field, value in (("head_sha", "0"*40), ("head_branch", "dev/dur-2.1.5-readiness"),
                             ("head_commit", {"tree_id": "0"*40}), ("head_repository", {"id": 96}),
                             ("path", ".github/workflows/2.1.5-dev.yml")):
            with self.subTest(field=field):
                api, route, _ = fixture_api("native")
                api.routes[route]["workflow_runs"][0][field] = value
                self.assertEqual(tracker.workflow_status(api, IDENTITY, "native")["status"], "no_exact_run")
                self.assertEqual(len(api.reads), 1)

    def test_newest_exact_run_is_not_hidden_by_older_success(self):
        api, route, _ = fixture_api("reproducibility")
        late = candidate_run("reproducibility", run_id=101, number=4)
        late.update(status="completed", conclusion="failure")
        api.routes[route].update(total_count=2, workflow_runs=[api.routes[route]["workflow_runs"][0], late])
        result = tracker.workflow_status(api, IDENTITY, "reproducibility")
        self.assertEqual((result["status"], result["run_id"]), ("completed_without_success", 101))
        late.update(status="queued", conclusion=None)
        self.assertEqual(tracker.workflow_status(api, IDENTITY, "reproducibility")["status"], "not_completed")
        self.assertEqual(len(api.reads), 2)

    def test_newest_exact_run_on_second_page_is_observed(self):
        api, route, _ = fixture_api("native")
        rows = [candidate_run("native", run_id=i, number=i) for i in range(1, 52)]
        rows[-1].update(status="queued", conclusion=None)
        api.routes[route] = {"total_count": 51, "workflow_runs": rows[:50]}
        second = route + "&page=2"
        api.routes[second] = {"total_count": 51, "workflow_runs": rows[50:]}
        result = tracker.workflow_status(api, IDENTITY, "native")
        self.assertEqual((result["status"], result["run_id"]), ("not_completed", 51))
        self.assertEqual(api.reads, [route, second, route])
        self.assertFalse(result["receipt_verified"])
        for total, tail in ((52, rows[50:]), (51, rows[:1]), (51, [])):
            with self.subTest(total=total, tail_size=len(tail)):
                api.routes[second] = {"total_count": total, "workflow_runs": tail}
                self.assertEqual(tracker.workflow_status(api, IDENTITY, "native")["status"],
                                 "lookup_unavailable")

    def test_filtered_search_saturation_fails_closed_without_more_requests(self):
        api, route, _ = fixture_api("native")
        api.routes[route]["total_count"] = 1000
        result = tracker.workflow_status(api, IDENTITY, "native")
        self.assertEqual(result["status"], "lookup_unavailable")
        self.assertEqual(api.reads, [route])

    def test_same_total_leading_page_mutation_fails_closed(self):
        api, route, _ = fixture_api("native")
        rows = [candidate_run("native", run_id=i, number=i) for i in range(1, 52)]
        first = {"total_count": 51, "workflow_runs": rows[:50]}
        second = {"total_count": 51, "workflow_runs": rows[50:]}
        revised = deepcopy(first)
        revised["workflow_runs"][0].update(run_attempt=3)
        requests = iter(((route, first), (route + "&page=2", second), (route, revised)))

        def fetch(path):
            expected_path, response = next(requests)
            self.assertEqual(path, expected_path)
            return response

        api.json = fetch
        result = tracker.workflow_status(api, IDENTITY, "native")
        self.assertEqual(result["status"], "lookup_unavailable")
        self.assertIn("changed during pagination", result["reason"])

    def test_retention_or_api_failure_is_not_reported_as_missing_run(self):
        api, route, base = fixture_api("native")
        api.routes["runs/100/artifacts?per_page=100"]["artifacts"][0]["expired"] = True
        status = tracker.workflow_status(api, IDENTITY, "native")
        self.assertEqual(status["status"], "successful_run_evidence_unavailable")
        self.assertNotIn("artifacts", status)
        api.routes[base]["run_attempt"] = 1
        self.assertEqual(tracker.workflow_status(api, IDENTITY, "native")["status"],
                         "successful_run_evidence_unavailable")
        api.routes[route]["total_count"] = 99
        self.assertEqual(tracker.workflow_status(api, IDENTITY, "native")["status"], "lookup_unavailable")
        self.assertEqual(tracker.workflow_status(FakeActions(), IDENTITY, "native")["status"], "lookup_unavailable")

    def test_local_tracker_uses_tracked_candidate_not_dirty_inventory_and_never_approves(self):
        with tempfile.TemporaryDirectory() as name:
            repo = Path(name)
            p.git(repo, "init", "-q")
            gate_file = repo / policy.GATES
            gate_file.parent.mkdir()
            gate_file.write_bytes(stability.CANDIDATES[policy.VERSION][0].read_bytes())
            for kind in KINDS:
                workflow = repo / tracker.workflow_path(kind)
                workflow.parent.mkdir(parents=True, exist_ok=True)
                workflow.write_text("# synthetic fixture\n")
            p.git(repo, "add", ".")
            p.git(repo, "-c", "user.name=Test fixture", "-c", "user.email=fixture@example.invalid",
                  "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "test fixture")
            commit = p.git(repo, "rev-parse", "HEAD").decode().strip()
            tree = p.git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
            gate_file.write_bytes(b"dirty is ignored")
            args = SimpleNamespace(repo=repo, commit=commit, tree=tree, bundle_dir=None,
                                   expected_bundle_sha256=None)
            doc = tracker.snapshot(args)
            self.assertEqual(doc["gates"]["required"], 17)
            self.assertEqual(doc["gates"]["verified"], doc["gates"]["required"] - len(doc["gates"]["blocked"]))
            self.assertEqual(doc["normative_input"]["status"], "missing_or_invalid_tracked_input")
            self.assertEqual({row["status"] for row in doc["workflows"].values()}, {"not_checked"})
            self.assertFalse(doc["publish_allowed"])
            api = FakeActions()
            route = tracker.run_route(commit)
            api.routes[route] = {"total_count": 0, "workflow_runs": []}
            checked = tracker.snapshot(args, api)
            self.assertEqual({row["status"] for row in checked["workflows"].values()}, {"no_exact_run"})
            self.assertEqual(api.reads, [route])
            args.bundle_dir = repo / "absent"
            args.expected_bundle_sha256 = "9"*64
            self.assertFalse(tracker.snapshot(args)["local_bundle"]["eligible_for_manual_review"])
            with self.assertRaisesRegex(ValueError, "candidate commit/tree mismatch"):
                tracker.snapshot(SimpleNamespace(**{**vars(args), "tree": "0"*40}))


if __name__ == "__main__":
    unittest.main()
