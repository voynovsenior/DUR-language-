"""Identify the standalone executable actually used by development replay."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import tempfile

import preflight214 as p


@contextmanager
def snapshot(path):
    """Run a bounded private byte snapshot, not the original mutable path."""
    path = path.resolve(strict=True)
    p.need(path.is_file(), f"not a regular executable: {path.name}")
    digest = hashlib.sha256()
    size = 0
    with tempfile.TemporaryDirectory(prefix="dur215-review-executable-") as directory:
        executable = Path(directory) / path.name
        with path.open("rb") as source, executable.open("xb") as target:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                size += len(chunk)
                p.need(size <= p.MAX_ZIP, "review executable exceeds 128 MiB")
                digest.update(chunk)
                target.write(chunk)
        p.need(size > 0, "empty review executable")
        executable.chmod(0o500)
        yield executable, digest.hexdigest()
