#!/usr/bin/env python3
"""Independent native package acceptance: run only a trusted local release binary.

Produce two archives, verify an extracted copy on the host, then mutate copies
for inspection-only rejection checks. Never execute modified package content.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import stat
import sys
import tempfile
import warnings
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import package as pack
import verify_package as verify


def acceptance(binary, commit):
    platform = pack.native_host()
    counts = Counter()

    def check(ok, group, detail):
        if not ok:
            raise AssertionError(f"{group}: {detail}")
        counts[group] += 1

    def reject(fn, group, detail):
        try:
            fn()
        except (ValueError, OSError, TypeError, KeyError, zipfile.BadZipFile):
            counts[group] += 1
        else:
            raise AssertionError(f"{group}: unexpectedly accepted {detail}")

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        a, checksum = pack.build_package(binary, platform, commit, root / "first")
        b, second_sum = pack.build_package(binary, platform, commit, root / "second")
        check(a.read_bytes() == b.read_bytes(), "reproducibility", "ZIP bytes differ")
        check(checksum.read_bytes() == second_sum.read_bytes(), "reproducibility", "checksum bytes differ")
        assert checksum.read_text() == f"{hashlib.sha256(a.read_bytes()).hexdigest()}  {a.name}\n"
        counts["integrity"] += 1
        data = verify.inspect(a, platform, commit, checksum)
        check(data[pack.BINARY_PATH] == binary.read_bytes(), "integrity", "wrong executable")
        smoke = verify.smoke(data, platform)
        check(smoke > 0, "native_smoke", "none performed")
        counts["native_smoke"] = smoke

        reject(lambda: pack.build_package(binary, platform, commit, a.parent), "no_clobber", "existing outputs")
        check(a.read_bytes() == b.read_bytes(), "no_clobber", "archive changed")
        check(checksum.read_bytes() == second_sum.read_bytes(), "no_clobber", "checksum changed")
        blocked = root / "blocked"
        blocked.mkdir()
        (blocked / checksum.name).symlink_to(root / "absent")
        reject(lambda: pack.build_package(binary, platform, commit, blocked), "no_clobber", "dangling destination symlink")
        check(not (blocked / a.name).exists(), "no_clobber", "partial output")
        link = root / "linked-compiler"
        link.symlink_to(binary)
        reject(lambda: pack.build_package(link, platform, commit, root / "symbolic"),
               "generator_rejection", "compiler symlink")
        other = "macOS-arm64" if platform == "Linux-x64" else "Linux-x64"
        reject(lambda: pack.build_package(binary, other, commit, root / "wrong-arch"),
               "generator_rejection", "mismatched platform")
        reject(lambda: pack.build_package(binary, platform, "invalid", root / "wrong-commit"),
               "generator_rejection", "malformed commit")
        different_commit = "1" * 40 if commit != "1" * 40 else "2" * 40
        reject(lambda: verify.inspect(a, platform, different_commit, checksum), "integrity", "wrong expected commit")
        reject(lambda: verify.inspect(a, other, commit, checksum), "integrity", "wrong expected platform")
        bogus = root / "bogus.sha256"
        bogus.write_text("0" * 64 + "  " + a.name + "\n")
        reject(lambda: verify.inspect(a, platform, commit, bogus), "integrity", "bad checksum")
        with zipfile.ZipFile(a) as z:
            original = {rec.filename: z.read(rec) for rec in z.infolist()}
            check(z.namelist() == sorted(original), "zip", "noncanonical order")
            check(all(rec.date_time == (1980, 1, 1, 0, 0, 0)
                      and rec.compress_type == zipfile.ZIP_STORED
                      for rec in z.infolist()), "zip", "noncanonical encoding")

        # Keep the expected count even when replacing a member with a hostile
        # alternate name, duplicate, or filesystem type.
        manifest = original["MANIFEST.json"]
        for label, name, content, attr in [
            ("traversal", "../README.md", original["README.md"], None),
            ("absolute", "/README.md", original["README.md"], None),
            ("backslash", "examples\\genesis\\README.md", original["README.md"], None),
            ("duplicate", "LICENSE", original["README.md"], None),
            ("symlink", "README.md", b"../out", stat.S_IFLNK | 0o777),
            ("directory-mode", "README.md", original["README.md"], stat.S_IFDIR | 0o755),
            ("bad-mode", "README.md", original["README.md"], stat.S_IFREG | 0o777),
            ("payload-edit", "README.md", original["README.md"] + b"\nmodified", None),
        ]:
            mutant = root / f"{label}.zip"
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=UserWarning, message="Duplicate name.*")
                with zipfile.ZipFile(mutant, "w") as z:
                    for n, val in sorted(original.items()):
                        info = pack.zip_entry(n if n != "README.md" else name)
                        if n == "README.md" and attr is not None:
                            info.external_attr = attr << 16
                        z.writestr(info, content if n == "README.md" else val)
            reject(lambda: verify.inspect(mutant, platform, commit), "zip_rejection", label)

        def edited(label, replacements, rehash=False):
            changed = dict(original)
            changed.update(replacements)
            if rehash:
                entries = json.loads(manifest)
                for n, value in replacements.items():
                    entries["files"][n] = {"size": len(value), "sha256": hashlib.sha256(value).hexdigest()}
                changed["MANIFEST.json"] = json.dumps(entries).encode()
            mutant = root / f"{label}.zip"
            with zipfile.ZipFile(mutant, "w") as z:
                for n, val in sorted(changed.items()):
                    z.writestr(pack.zip_entry(n), val)
            reject(lambda: verify.inspect(mutant, platform, commit), "manifest_rejection", label)

        edited("duplicate-json-key", {"MANIFEST.json": manifest.replace(b"{", b'{"version":"3.0.0-dev",', 1)})
        edited("malformed-json", {"MANIFEST.json": b"not-json"})
        bad_manifest = json.loads(manifest)
        bad_manifest["files"].pop("README.md")
        edited("missing-entry", {"MANIFEST.json": json.dumps(bad_manifest).encode()})
        fixture = "examples/genesis/morph_demo.dur"
        edited("forged-fixture", {fixture: original[fixture] + b"\n"}, True)
        exe = bytearray(original[pack.BINARY_PATH])
        if platform == "Linux-x64":
            exe[18:20] = b"\xb7\x00"  # EM_AARCH64, not EM_X86_64.
        else:
            exe[4:8] = b"\x07\x00\x00\x01"  # CPU_TYPE_X86_64.
        edited("forged-architecture", {pack.BINARY_PATH: bytes(exe)}, True)
    return counts


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    p.add_argument("--commit", required=True)
    opt = p.parse_args()
    counts = acceptance(opt.binary.resolve(strict=True), opt.commit)
    print(json.dumps({"result": "passed", "checks": counts, "total": sum(counts.values()),
                      "scope": "trusted native preview packaging, not provenance or certification"}, sort_keys=True))
