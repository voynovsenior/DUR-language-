#!/usr/bin/env python3
"""Verify the shipped CLI discovery and representative wire/diagnostic contracts."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

import spec_matrix as checker


SUITES = ("2.1.5-dev", "2.1.5")
PROTOCOLS = {
    "dur-next": {"check_json", "check_primary_range", "check_metrics_json", "check_batch_json", "check_overlay_json", "check_project_overlay_json", "check_project_overlay_session", "package_check_json", "deterministic_native",
                 "check_deterministic_json", "package_check_deterministic_json", "format_stdin",
                 "c_abi", "c_word_abi", "c_record_abi", "freestanding_scalar", "scalar_interfaces",
                 "provider_object", "provider_consumer_set"},
    "dur": {"dur0", "dur1", "dur2_integer", "dur3_transaction", "d3s_state", "d3t_state_text",
            "dur3_batch", "ledger_transfer", "dur3_source_conditions", "dur3_source_helpers", "dur3_args", "dur3_readonly_batch_args", "dur3_helper_chains", "dur3_bool_locals"},
}


def run(tool, args, folder, env, code=0):
    out = subprocess.run([tool, *args], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                         capture_output=True, timeout=15, check=False)
    checker.need(out.returncode == code and not out.stderr,
                 f"{Path(tool).name} {args}: exit {out.returncode}, stderr={out.stderr[:300]!r}")
    checker.need(len(out.stdout) <= 65536, "CLI response is too large")
    return out.stdout.decode("utf-8").strip()


def discover(tool, binary, suite, folder, env):
    info = checker.parse(run(tool, ["--protocol-json"], folder, env))
    checker.fields(info, ("protocol", "schema", "binary", "suite_version", "tool_version", "interfaces"),
                   "CLI protocol response")
    checker.need(info["protocol"] == "dur-cli" and type(info["schema"]) is int and info["schema"] == 1
                 and info["binary"] == binary, "unexpected CLI protocol identity")
    checker.need(type(info["tool_version"]) is str and info["tool_version"]
                 and info["suite_version"] == suite
                 and run(tool, ["--suite-version"], folder, env) == suite,
                 "CLI suite mismatch")
    version_prefix = "DUR Next " if binary == "dur-next" else "DUR "
    checker.need(run(tool, ["--version"], folder, env) == version_prefix + info["tool_version"],
                 "CLI tool version mismatch")
    interfaces = info["interfaces"]
    checker.need(type(interfaces) is dict and PROTOCOLS[binary] <= interfaces.keys()
                 and all(type(interfaces[k]) is int and interfaces[k] == 1 for k in PROTOCOLS[binary]),
                 "unexpected CLI interface versions")
    return info


def check_utf8_inputs(compiler, folder, env):
    """Exercise raw file decoding through both public diagnostic commands."""
    src = folder / "main.dur"
    imported = folder / "values.dur"
    manifest = folder / "dur.project"
    manifest_bytes = manifest.read_bytes()
    src.write_bytes(b"import values; int main(){return answer();}\n")
    prefix = "module values; int answer(){return 42;}\r\n// café 🦀 ".encode("utf-8")
    direct = ["check-json", src]
    package = ["package", "check-json", folder]

    def check(args, stage=None):
        info = checker.parse(run(compiler, args, folder, env, code=int(stage is not None)))
        if stage is None:
            checker.need(info == {"ok": True, "diagnostic": None} and info["ok"] is True,
                         "valid UTF-8 project rejected")
            return
        checker.fields(info, ("ok", "diagnostic"), "UTF-8 check response")
        checker.need(info["ok"] is False, "invalid UTF-8 accepted")
        diagnostic = info["diagnostic"]
        checker.validate_diagnostic_fields(diagnostic, stage)
        checker.need(diagnostic["severity"] == "error", "missing UTF-8 error severity")
        return diagnostic

    imported.write_bytes(prefix + "€".encode("utf-8"))
    check(direct)
    check(package)
    for invalid in (b"\x80", b"\xc0\xaf", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xf0\x9f"):
        imported.write_bytes(prefix + invalid)
        diagnostic = check(direct, "load")
        checker.need(check(package, "load") == diagnostic, "source/package decoding disagrees")
        checker.need(f"values.dur: byte {len(prefix)}: invalid UTF-8" in diagnostic["message"],
                     "incorrect imported source or UTF-8 byte offset")

    imported.write_bytes(prefix)
    manifest.write_bytes(manifest_bytes + b"\xff")
    check(direct)
    diagnostic = check(package, "project")
    checker.need(f"dur.project: byte {len(manifest_bytes)}: invalid UTF-8" in diagnostic["message"],
                 "incorrect manifest decoding diagnostic")
    manifest.write_bytes(manifest_bytes)


def check_syntax_locations(compiler, folder, env):
    """Check original UTF-8 positions and exact toolchain-free protocol parity."""
    entry = folder / "main.dur"
    leaf = folder / "syntax.dur"
    saved = entry.read_bytes()
    good = "import syntax; int main(){return 42;}".encode("utf-8")
    direct = ["check-json", entry]
    try:
        for bad, marker, path in (
                ("/* café 🦀 */ int main(){return @;}", "@", entry),
                ("/* café 🦀 */ int main(){return 42;", "", entry),
                ("module syntax;\r\nint helper(){return €;}", "€", leaf),
                ("module /* café */ 😃;", "😃", leaf)):
            entry.write_bytes(good)
            source = bad.encode("utf-8")
            path.write_bytes(source)
            report = checker.parse(run(compiler, direct, folder, env, code=1))
            issue = report["diagnostic"]
            checker.validate_diagnostic_fields(issue, "load")
            token = marker.encode("utf-8")
            start = source.index(token) if token else len(source)
            checker.need(report["ok"] is False and issue["primary"] ==
                         {"file": path.name, "start": start, "end": start + len(token)},
                         f"wrong source location for {path.name}")
            for args in (["package", "check-json", folder],
                         ["check-deterministic-json", entry]):
                checker.need(checker.parse(run(compiler, args, folder, env, code=1)) == report,
                             "syntax error changed between check interfaces")
            timed = checker.parse(run(compiler, ["check-metrics-json", entry], folder, env, code=1))
            checker.need(timed["report"] == report and timed["timings"]["type_ns"] is None
                         and timed["timings"]["ownership_ns"] is None,
                         "syntax error was lost or passed load in metrics")
    finally:
        entry.write_bytes(saved)
        leaf.unlink(missing_ok=True)


def check_batch_diagnostics(compiler, folder, env):
    """Compare every batch entry with the same shipped standalone interface."""
    accepted = folder / "entrée 🦀.dur"
    bad_type = folder / "bad type.dur"
    bad_input = folder / "bad UTF-8.dur"
    missing = folder / "absent.dur"
    accepted.write_bytes(b"int main(){return 42;}\n")
    bad_type.write_bytes(b"int main(){return false;}\n")
    bad_input.write_bytes(b"// \xff\nint main(){return 42;}\n")

    direct = {}
    for path, stage in ((accepted, None), (bad_type, "type"),
                        (bad_input, "load"), (missing, "load")):
        report = checker.parse(run(compiler, ["check-json", path], folder, env,
                                   code=int(stage is not None)))
        checker.fields(report, ("ok", "diagnostic"), "standalone JSON report")
        checker.need(report["ok"] is (stage is None), "wrong standalone result")
        if stage is None:
            checker.need(report["diagnostic"] is None, "unexpected accepted diagnostic")
        else:
            checker.validate_diagnostic_fields(report["diagnostic"], stage)
        direct[path] = report

    def batch(paths, ok):
        result = checker.parse(run(compiler, ["check-batch-json", *paths], folder, env,
                                   code=int(not ok)))
        checker.fields(result, ("schema", "ok", "reports"), "batch JSON response")
        checker.need(type(result["schema"]) is int and result["schema"] == 1
                     and result["ok"] is ok and result["reports"] == [direct[p] for p in paths],
                     "batch results do not match standalone checks in argument order")

    batch([bad_type, accepted, bad_input, missing, accepted], False)
    batch([accepted] * 32, True)
    excess = subprocess.run([compiler, "check-batch-json", *([missing] * 33)],
                            cwd=folder, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=15, check=False)
    checker.need(excess.returncode == 1 and not excess.stdout
                 and b"requires 1..=32 entry files" in excess.stderr
                 and len(excess.stderr) <= 512,
                 "oversized batch was not rejected before checking any files")


def check_overlay_diagnostics(compiler, folder, env):
    entry = folder / "draft entrée.dur"
    saved = b"int main(){return false;}\n"
    entry.write_bytes(saved)
    accepted = b"int main(){return 42;}"
    bad = b"// invalid \xff\n"

    def overlay(source, code):
        proc = subprocess.run([compiler, "check-overlay-json", entry], input=source, cwd=folder,
                              env=env, capture_output=True, timeout=15, check=False)
        checker.need(proc.returncode == code and not proc.stderr and len(proc.stdout) <= 65536,
                     "unexpected overlay exit or response")
        checker.need(entry.read_bytes() == saved, "overlay modified saved source")
        return checker.parse(proc.stdout.decode("utf-8"))

    checker.need(overlay(accepted, 0) == {"ok": True, "diagnostic": None},
                 "valid unsaved source did not supersede the saved diagnostic")
    expected = checker.parse(run(compiler, ["check-json", entry], folder, env, code=1))
    checker.need(overlay(saved, 1) == expected, "saved source and overlay diagnostics disagree")
    for source, message in ((bad, "byte 11: invalid UTF-8"),
                            (b" " * 65537, "source byte limit (65536)")):
        report = overlay(source, 1)
        checker.need(report["ok"] is False, "invalid overlay accepted")
        checker.validate_diagnostic_fields(report["diagnostic"], "load")
        checker.need(message in report["diagnostic"]["message"], "overlay byte error mismatch")


def check_project_overlays(compiler, folder, env):
    project = folder / "project overlays"
    project.mkdir()
    entry, provider = project / "main.dur", project / "values.dur"
    saved_entry = b"module app scoped;int main(){return false;}"
    saved_provider = b"module values;pub int answer(){return 40;}"
    entry.write_bytes(saved_entry)
    provider.write_bytes(saved_provider)
    unsaved_entry = b"module app scoped;import values;int main(){return values.answer(42);}"
    unsaved_provider = "module values;\r\n/* 🦀 */ pub int answer(int n){return n;}"

    def report(provider_text, status):
        overlay = [(b"main.dur", unsaved_entry), (b"values.dur", provider_text.encode())]
        frame = b"DUR-OVERLAY-1\n" + b"".join(
            name + b"\t" + str(len(data)).encode("ascii") + b"\n" + data
            for name, data in overlay
        )
        result = subprocess.run([compiler, "check-project-overlay-json", entry],
                                input=frame, cwd=folder, env=env, capture_output=True,
                                timeout=15, check=False)
        checker.need(result.returncode == status and not result.stderr,
                     "wrong project overlay status or stderr")
        return checker.parse(result.stdout.decode("utf-8"))

    checker.need(report(unsaved_provider, 0) == {"ok": True, "diagnostic": None},
                 "multi-file overlay was not applied to the reachable project")
    bad = unsaved_provider.replace("return n;", "return false;")
    start = bad.encode("utf-8").index(b"false")
    diagnostic = report(bad, 1)["diagnostic"]
    checker.validate_diagnostic_fields(diagnostic, "type")
    checker.need(diagnostic["primary"] == {"file": "values.dur", "start": start, "end": start+5},
                 "dependency diagnostic did not use the unsaved byte positions")
    frame = (b"DUR-OVERLAY-1\nmain.dur\t" + str(len(unsaved_entry)).encode("ascii") + b"\n"
             + unsaved_entry + b"values.dur\t" + str(len(unsaved_provider.encode())).encode("ascii")
             + b"\n" + unsaved_provider.encode())
    request = b"overlay %d\n" % len(frame) + frame
    session = subprocess.run([compiler, "check-session", entry], input=request * 2,
                             cwd=folder, env=env, capture_output=True, timeout=15, check=False)
    checker.need(session.returncode == 0 and not session.stderr, "project overlay session failed")
    replies = [checker.parse(line.decode("utf-8")) for line in session.stdout.splitlines()]
    checker.need(len(replies) == 2, "wrong project overlay session response count")
    for item, hits, misses in zip(replies, (0, 2), (2, 0), strict=True):
        checker.need(item["report"] == {"ok": True, "diagnostic": None}
                     and item["cache"]["hits"] == hits and item["cache"]["misses"] == misses,
                     "wrong overlay report or exact-snapshot cache reuse")
    checker.need(entry.read_bytes() == saved_entry and provider.read_bytes() == saved_provider,
                 "project overlay wrote a source file")


def check_deterministic_diagnostics(compiler, folder, env):
    entry = folder / "main.dur"
    manifest = folder / "dur.project"
    saved_entry, saved_manifest = entry.read_bytes(), manifest.read_bytes()
    standalone = ["check-deterministic-json", entry]
    package = ["package", "check-deterministic-json", folder]
    try:
        for text, stage in (
            ("int main(){return 42;}", None),
            ("int main(){return false;}", "type"),
            ("int unchecked(){float64 v=1.0;return 0;}int main(){return 42;}", "profile"),
        ):
            entry.write_text(text, encoding="utf-8")
            code = int(stage is not None)
            direct = checker.parse(run(compiler, standalone, folder, env, code))
            packaged = checker.parse(run(compiler, package, folder, env, code))
            checker.need(direct == packaged and direct["ok"] is (stage is None),
                         "deterministic source/package admission diagnostics disagree")
            if stage is None:
                checker.need(direct["diagnostic"] is None, "unexpected profile success diagnostic")
            else:
                checker.validate_diagnostic_fields(direct["diagnostic"], stage)
        manifest.write_text("name=invalid\n", encoding="utf-8")
        error = checker.parse(run(compiler, package, folder, env, code=1))
        checker.need(error["ok"] is False, "invalid manifest accepted by deterministic check")
        checker.validate_diagnostic_fields(error["diagnostic"], "project")
    finally:
        entry.write_bytes(saved_entry)
        manifest.write_bytes(saved_manifest)


def verify(compiler, vm, suite):
    compiler, vm = compiler.resolve(strict=True), vm.resolve(strict=True)
    env = {k: v for k, v in os.environ.items() if k.upper() not in
           ("PATH", "CARGO", "RUSTC", "RUSTUP_HOME", "CARGO_HOME", "DUR_STORAGE_ROOT", "DUR_NET_ADDR")}
    with tempfile.TemporaryDirectory(prefix="dur215-protocol-") as tmp:
        folder = Path(tmp)
        empty = folder / "empty"
        empty.mkdir()
        env["PATH"] = str(empty)
        compiler_info = discover(compiler, "dur-next", suite, folder, env)
        vm_info = discover(vm, "dur", suite, folder, env)
        src = folder / "main.dur"
        manifest = folder / "dur.project"
        manifest.write_bytes(b"name=protocol_test\nversion=1.0.0\nentry=main.dur\n")
        src.write_text("int main() { return 42; }", encoding="utf-8")
        for args in (["check-json", src], ["package", "check-json", folder]):
            info = checker.parse(run(compiler, args, folder, env))
            checker.need(info == {"ok": True, "diagnostic": None}, "unexpected successful check shape")
        src.write_text("int main() { bool flag = 2; return 42; }", encoding="utf-8")
        for args in (["check-json", src], ["package", "check-json", folder]):
            info = checker.parse(run(compiler, args, folder, env, code=1))
            checker.fields(info, ("ok", "diagnostic"), "check-json response")
            checker.need(info["ok"] is False, "unexpected accepted invalid program")
            checker.validate_diagnostic_fields(info["diagnostic"], "type")
        rejected = checker.parse(run(compiler, ["check-metrics-json", src], folder, env, code=1))
        checker.need(rejected["report"]["ok"] is False
                     and rejected["timings"]["ownership_ns"] is None,
                     "type rejection unexpectedly reached ownership analysis")
        checker.validate_diagnostic_fields(rejected["report"]["diagnostic"], "type")
        src.write_text("int main() { return 42; }", encoding="utf-8")
        observed = checker.parse(run(compiler, ["check-metrics-json", src], folder, env))
        checker.fields(observed, ("schema", "timings", "report"), "check phase observation")
        checker.need(type(observed["schema"]) is int and observed["schema"] == 1
                     and observed["report"] == {"ok": True, "diagnostic": None},
                     "wrong successful phase observation")
        checker.fields(observed["timings"], ("load_ns", "type_ns", "ownership_ns"), "check phase timings")
        checker.need(all(type(value) is int and value >= 0 for value in observed["timings"].values()),
                     "missing elapsed phase on successful check")
        spelling = "/* 🦀 */ int main(){return missing;}".encode("utf-8")
        src.write_bytes(spelling)
        missing = spelling.index(b"missing")
        report = checker.parse(run(compiler, ["check-json", src], folder, env, code=1))
        issue = report["diagnostic"]
        checker.validate_diagnostic_fields(issue, "type")
        checker.need(issue["primary"] == {"file": "main.dur", "start": missing, "end": missing+7},
                     "wrong structured byte location for unresolved value")
        check_utf8_inputs(compiler, folder, env)
        check_syntax_locations(compiler, folder, env)
        check_batch_diagnostics(compiler, folder, env)
        check_overlay_diagnostics(compiler, folder, env)
        check_project_overlays(compiler, folder, env)
        check_deterministic_diagnostics(compiler, folder, env)
        provider = folder / "provider.dur"
        provider.write_bytes(b"module lib.math; pub pure int answer(int x){return x+1;}\n")
        contract = "DUR-PURE-SCALAR-INTERFACE-1\nlib.math\nint answer int"
        checker.need(run(compiler, ["emit-interface", provider], folder, env) == contract,
                     "unexpected compiler interface text")
        pinned = folder / "pinned.duri"
        pinned.write_bytes((contract + "\n").encode("ascii"))
        checker.need(run(compiler, ["verify-interface", provider, pinned], folder, env) ==
                     "OK (provider interface verified)", "provider interface verification failed")
        provider.unlink()
        src.write_bytes(b"module app scoped; import lib.math; int main(){return lib.math.answer(41);}\n")
        checker.need(run(compiler, ["check-with-interfaces", src, pinned, pinned], folder, env) ==
                     "OK (interface check only)", "source-isolated consumer check failed")
        state = folder / "empty-and-min.d3s"
        checker.need(run(vm, ["make-dur3-state", state, "0", "-9223372036854775808"], folder, env) == "OK",
                     "state construction failed")
        checker.need(state.read_bytes() == struct.pack("<4sIqq", b"D3S1", 2, 0, -(1 << 63)),
                     "portable signed state encoding mismatch")
        checker.need(checker.parse(run(vm, ["inspect-dur3-state", state], folder, env)) ==
                     {"profile": "dur3-transaction-v1", "slots": ["0", "-9223372036854775808"]},
                     "portable inspect JSON mismatch")
    return {"schema": 1, "suite_version": suite, "verified_without_toolchain": True,
            "stable_release_verified": False, "binaries": [compiler_info["binary"], vm_info["binary"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--vm", required=True, type=Path)
    parser.add_argument("--suite", choices=SUITES, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.compiler, args.vm, args.suite), sort_keys=True))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as err:
        parser.exit(1, f"CLI protocol verification failed: {err}\n")


if __name__ == "__main__":
    main()
