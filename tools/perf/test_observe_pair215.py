import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import observe_pair215 as paired


class PairedObservationTests(unittest.TestCase):
    def inputs(self, **overrides):
        state = dict(samples=21, modules=4, runner_id=None, baseline="1" * 40,
                     candidate="2" * 40, repo=Path("."), order="baseline-first")
        state.update(overrides)
        return SimpleNamespace(**state)

    def test_refuses_unselected_revisions_and_reused_binary_source(self):
        for ref in ("HEAD", "v2.1.5", "a" * 39, "A" * 40, "0" * 40):
            with self.assertRaisesRegex(ValueError, "exact Git commit"):
                paired.identify(Path("."), ref)
        with self.assertRaisesRegex(ValueError, "must differ"):
            paired.verify_pair(self.inputs(candidate="1" * 40))

    def test_refuses_a_dedicated_runner_claim_on_shared_ci(self):
        flags = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted"}
        with mock.patch.dict(os.environ, flags, clear=True):
            with self.assertRaisesRegex(ValueError, "local or self-hosted"):
                paired.verify_pair(self.inputs(runner_id="candidate-host"))
        with self.assertRaisesRegex(ValueError, "20..101"):
            paired.verify_pair(self.inputs(samples=19))

    def test_never_reuses_existing_output_or_builds_into_it(self):
        with tempfile.TemporaryDirectory() as name:
            output = Path(name) / "existing"
            output.mkdir()
            marker = output / "untouched"
            marker.write_bytes(b"keep")
            with mock.patch.object(paired, "identify", return_value={"commit": "unused"}), \
                 mock.patch.object(paired, "native_variant", return_value="Linux-x64"), \
                 mock.patch.object(paired, "selected_toolchain") as toolchain:
                with self.assertRaisesRegex(ValueError, "must be new"):
                    paired.verify_pair(self.inputs(output=output))
            toolchain.assert_not_called()
            self.assertEqual(list(output.iterdir()), [marker])
            self.assertEqual(marker.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
