#!/usr/bin/env python3
"""Propose a canonical 2.1.4 evidence bundle; never create or approve a release."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from zipfile import BadZipFile
from zlib import error as ZlibError

import preflight214 as p


def reference(root, name, limit):
    path = root / p.relative(name)
    return {"path": name, "sha256": p.digest(p.read(path, limit))}


def prepare(args):
    blocked, gates, identity, normative = p.candidate_inputs(args.repo, args.commit, args.tree)
    if blocked:
        return None, blocked
    root = args.evidence_dir.resolve(strict=True)
    p.need(root.is_dir(), "expected an evidence directory")
    reports = {kind: reference(root, f"{kind}.json", p.MAX_JSON) for kind in sorted(p.REPORTS)}
    assets = {variant: reference(root, f"DUR-Next-{p.VERSION}-{variant}.zip", p.MAX_ZIP)
              for variant in sorted(p.HOSTS)}
    proposal = {"schema": 1, "candidate": identity, "reports": reports, "assets": assets}
    p.verify_contents(root, proposal, identity, gates, normative)
    raw = (json.dumps(proposal, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    return raw, []


def event(**fields):
    print(json.dumps({"publish_allowed": False, **fields}, sort_keys=True), file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--commit", required=True, help="independently selected candidate object ID")
    parser.add_argument("--tree", required=True, help="independently selected exact source tree")
    parser.add_argument("--evidence-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        raw, blocked = prepare(args)
        if blocked:
            event(proposal_created=False, blocked=blocked)
            return 1
        sys.stdout.buffer.write(raw)
        event(proposal_created=True, proposal_sha256=p.digest(raw), protected_approval_required=True)
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError, BadZipFile,
            ZlibError, subprocess.SubprocessError) as err:
        event(proposal_created=False, error=str(err))
        return 2


if __name__ == "__main__":
    sys.exit(main())
