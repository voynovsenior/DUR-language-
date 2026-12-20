import copy
import unittest
from unittest.mock import patch

import dev_upload_recovery215 as d


class Recovery(unittest.TestCase):
    def setUp(self):
        self.c = "a" * 40
        self.r = dict(id=910, run_attempt=1, head_sha=self.c, path=d.WORKFLOW, event="push",
                      head_branch=d.BRANCH, repository={"full_name": d.REPO},
                      head_repository={"full_name": d.REPO}, status="completed", conclusion="failure")
        self.j = dict(id=915, run_id=910, run_attempt=1, head_sha=self.c, name="2.1.5-dev (macOS-arm64)",
                      status="completed", conclusion="failure", steps=[dict(name=n, conclusion="success")
                      for n in d.PREP] + [dict(name=d.UPLOAD, conclusion="failure")])
        self.logs = self.j["name"] + "\t" + d.UPLOAD + "\t2026-12-20 ##[error]getaddrinfo ENOTFOUND host"

    def check(self, run=None, job=None, logs=None, **kw):
        return d.decide(self.c, "macOS-arm64", 910, 1, 915, run or self.r, job or self.j,
                        self.logs if logs is None else logs,
                        kw.get("listing", {"total_count": 0, "artifacts": []}))

    def test_exact_failure_only(self):
        self.assertEqual(self.check(), "gh run rerun --repo voynovsenior/DUR-language- --job 915")

    def test_identity_and_lifecycle(self):
        for kind, field, val in [("run","status","in_progress"), ("run","head_branch","main"),
                ("run","path",".github/workflows/2.1.5-stable-native.yml"), ("run","event","pull_request"),
                ("run","head_repository",{"full_name":"another/fork"}), ("run","run_attempt",2),
                ("job","id",919), ("job","run_id",100), ("job","run_attempt",2),
                ("job","head_sha","b"*40), ("job","conclusion","success")]:
            original = self.r if kind == "run" else self.j
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(**{kind:{**original,field:val}})

    def test_no_retry_for_missing_preconditions(self):
        for ix in range(len(d.PREP)):
            for mode in ("failure","duplicate","missing","wrong-order"):
                j=copy.deepcopy(self.j)
                if mode=="failure": j["steps"][ix]["conclusion"]="failure"
                elif mode=="duplicate": j["steps"].append(j["steps"][ix])
                elif mode=="missing": del j["steps"][ix]
                else: j["steps"].append(j["steps"].pop(ix))
                with self.subTest(ix=ix,mode=mode), self.assertRaises(ValueError):
                    self.check(job=j)
        with self.assertRaises(ValueError):
            self.check(job={**self.j,"steps":self.j["steps"]+[dict(name="Cleanup",conclusion="failure")]})

    def test_error_belongs_to_failed_step(self):
        for logs in ("", self.logs.replace(d.UPLOAD,"Compiler tests"), self.logs.replace("##[error]",""),
                     self.logs.replace("ENOTFOUND","permission denied"), self.logs.replace("arm64","x64")):
            with self.subTest(logs=logs), self.assertRaises(ValueError):
                self.check(logs=logs)

    def test_artifact_listing_is_explicitly_empty(self):
        name = d.artifact_name("macOS-arm64", 1)
        for listing in (None, {}, [], {"total_count": False, "artifacts": []},
                        {"total_count": 0, "artifacts": None}, {"total_count": 0, "artifacts": {}},
                        {"total_count": 1, "artifacts": []}, {"total_count": 0, "artifacts": [{}]},
                        {"total_count": 1, "artifacts": [{"name": "another-attempt"}]},
                        {"total_count": 1, "artifacts": [{"name": name, "expired": True}]},
                        {"total_count": 1, "artifacts": [{"name": name, "size_in_bytes": 0}]}):
            with self.subTest(listing=listing), self.assertRaisesRegex(ValueError, "artifact"):
                self.check(listing=listing)

    def test_cli_uses_exact_name_and_bounded_get_without_rerunning(self):
        import json
        from io import StringIO
        argv = ["planner", "--commit", self.c, "--variant", "macOS-arm64",
                "--run", "910", "--attempt", "1", "--job", "915"]
        outputs = [json.dumps(self.r), json.dumps(self.j), self.logs,
                   json.dumps({"total_count": 0, "artifacts": []})]
        with patch.object(d.sys, "argv", argv), patch.object(d.sys, "stdout", StringIO()) as out, \
                patch.object(d.subprocess, "check_output", side_effect=outputs) as read:
            self.assertEqual(d.main(), 0)
            self.assertIn("Not executed.", out.getvalue())
        self.assertEqual(read.call_count, 4)
        self.assertEqual(read.call_args.args[0],
                         ["gh", "api", "--method", "GET", f"repos/{d.REPO}/actions/runs/910/artifacts",
                          "-f", "name=DUR-Next-2.1.5-dev-macOS-arm64-attempt-1", "-F", "per_page=1"])
