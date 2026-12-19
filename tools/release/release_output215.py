"""Local-only release staging. Commit the completion marker after all other files."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import tempfile

import preflight214 as p


def exact_inventory(path, names):
    p.need(path.is_dir() and not path.is_symlink(), "expected a real release evidence directory")
    root = path.resolve(strict=True)
    entries = {item.name: item for item in root.iterdir()}
    p.need(entries.keys() == set(names), "missing or unexpected release evidence file")
    p.need(all(item.is_file() and not item.is_symlink() for item in entries.values()),
           "release evidence files must be regular files, never symlinks")
    return root


@contextmanager
def new_stage(destination):
    parent = destination.parent.resolve(strict=True)
    final = parent / destination.name
    p.need(parent.is_dir() and bool(destination.name) and not os.path.lexists(final),
           "release output directory must be new")
    with tempfile.TemporaryDirectory(prefix=".dur215-evidence-", dir=parent) as temp:
        yield Path(temp), final


def retain(stage, destination, marker):
    entries = {item.name: item for item in stage.iterdir()}
    p.need(marker in entries and all(item.is_file() and not item.is_symlink() for item in entries.values()),
           "completed stage requires a regular manifest")
    # Refuse races and existing output. All contents were checked in the private stage.
    destination.mkdir(mode=0o700)
    created = []
    try:
        for name in sorted(entries.keys() - {marker}) + [marker]:
            out = destination / name
            with entries[name].open("rb") as source, out.open("xb") as sink:
                created.append(out)
                shutil.copyfileobj(source, sink, 1024 * 1024)
    except BaseException:
        for out in reversed(created):
            out.unlink()
        destination.rmdir()
        raise
