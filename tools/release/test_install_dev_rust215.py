import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from install_dev_rust215 import PIN, install


class RustInstallTest(unittest.TestCase):
    def simulate(self, failures):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp, "rustup.py")
            log = Path(tmp, "calls")
            fake.write_text(
                "import json,sys\nfrom pathlib import Path\n"
                "p=Path(sys.argv[1]); n=len(p.read_text().splitlines()) if p.exists() else 0\n"
                "with p.open('a') as f: f.write(json.dumps(sys.argv[2:])+'\\n')\n"
                f"failures={failures!r}\n"
                "if n<len(failures): print(failures[n],file=sys.stderr); sys.exit(9)\n", encoding="utf-8")
            delays = []
            with contextlib.redirect_stdout(io.StringIO()):
                result = install((sys.executable, str(fake), str(log)), delays.append)
            calls = [json.loads(row) for row in log.read_text().splitlines()]
            self.assertTrue(all(c == ["toolchain", "install", PIN, "--profile", "minimal"] for c in calls))
            return result, len(calls), delays

    dns = ("error: could not download file from 'https://static.rust-lang.org/dist/' to '/tmp/rustup': "
           "error sending request: client error (Connect): dns error: failed to lookup address information: "
           "nodename nor servname provided, or not known")

    def test_dns_recovery_and_exhaustion(self):
        for failures, wanted in (([], (0, 1, [])), ([self.dns], (0, 2, [2])),
                                 ([self.dns]*2, (0, 3, [2, 4])), ([self.dns]*3, (9, 3, [2, 4]))):
            with self.subTest(failures=len(failures)):
                self.assertEqual(self.simulate(failures), wanted)

    def test_non_dns_failures_stop_without_retry(self):
        for msg in ("error: toolchain not found", "error: checksum failed",
                    "error: could not download file: invalid certificate", "error: permission denied"):
            with self.subTest(msg=msg):
                self.assertEqual(self.simulate([msg]), (9, 1, []))
        self.assertEqual(self.simulate([self.dns, "error: checksum failed"]), (9, 2, [2]))


if __name__ == "__main__":
    unittest.main()
