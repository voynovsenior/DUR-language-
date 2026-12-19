#![forbid(unsafe_code)]

use std::fs;
use std::path::Path;
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

const MIN: &str = "-9223372036854775808";
const NEXT: &str = env!("CARGO_BIN_EXE_dur-next");
const DUR: &str = env!("CARGO_BIN_EXE_dur");
const LEGACY: &str = env!("CARGO_BIN_EXE_durc");

struct Work(std::path::PathBuf);
impl Work {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let sequence = NEXT.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!(
            "dur215-signed-min-{}-{}-{sequence}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Work {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn call(tool: &str, cwd: &Path, args: &[&str]) -> Output {
    Command::new(tool)
        .current_dir(cwd)
        .args(args)
        .output()
        .unwrap()
}

fn ok(out: Output, expected: &str) {
    assert!(out.status.success(), "{out:?}");
    assert!(out.stderr.is_empty(), "{out:?}");
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim_end(), expected);
}

#[test]
fn signed_min_is_a_constant_across_native_and_all_portable_profiles() {
    let dir = Work::new();
    fs::write(
        dir.0.join("min.dur"),
        format!("int main() {{ return {MIN}; }}"),
    )
    .unwrap();
    ok(call(LEGACY, &dir.0, &["min.dur"]), MIN);
    ok(call(NEXT, &dir.0, &["check", "min.dur"]), "OK");
    ok(call(NEXT, &dir.0, &["run", "min.dur"]), MIN);
    ok(call(NEXT, &dir.0, &["run-deterministic", "min.dur"]), MIN);
    for (build, magic) in [
        ("build", b"DUR0"),
        ("build-flow", b"DUR1"),
        ("build-loop", b"DUR2"),
        ("build-transaction", b"DUR3"),
    ] {
        let code = format!("{build}.durb");
        ok(call(DUR, &dir.0, &[build, "min.dur", &code]), "");
        assert_eq!(&fs::read(dir.0.join(&code)).unwrap()[..4], magic);
        if magic != b"DUR3" {
            ok(call(DUR, &dir.0, &["run", &code]), MIN);
        } else {
            ok(call(DUR, &dir.0, &["make-dur3-state", "input"]), "OK");
            ok(
                call(
                    DUR,
                    &dir.0,
                    &["run-dur3-v1", &code, "input", "output", "--fuel", "2"],
                ),
                r#"{"profile":"dur3-transaction-v1","outcome":"committed","value":-9223372036854775808,"fuel_used":2}"#,
            );
        }
    }
}

#[test]
fn only_a_direct_unary_minus_admits_the_minimum_magnitude() {
    let dir = Work::new();
    for expression in [
        "9223372036854775808",
        "-(9223372036854775808)",
        "-9223372036854775809",
    ] {
        fs::write(
            dir.0.join("range.dur"),
            format!("int main() {{ return {expression}; }}"),
        )
        .unwrap();
        for (tool, args) in [
            (LEGACY, &["range.dur"][..]),
            (NEXT, &["check", "range.dur"]),
            (NEXT, &["check-deterministic", "range.dur"]),
            (DUR, &["check", "range.dur"]),
            (DUR, &["check-flow", "range.dur"]),
            (DUR, &["check-loop", "range.dur"]),
            (DUR, &["check-transaction", "range.dur"]),
        ] {
            let out = call(tool, &dir.0, args);
            assert_eq!(out.status.code(), Some(1), "{tool} {args:?}: {out:?}");
            let diagnostic = String::from_utf8_lossy(&out.stderr);
            assert!(diagnostic.contains("range"), "{diagnostic}");
        }
    }
    fs::write(
        dir.0.join("trap.dur"),
        format!("int main() {{ return -({MIN}); }}"),
    )
    .unwrap();
    let out = call(NEXT, &dir.0, &["run-deterministic", "trap.dur"]);
    assert_eq!(out.status.code(), Some(1), "{out:?}");
    assert!(out.stdout.is_empty());
    assert!(
        String::from_utf8_lossy(&out.stderr).contains("negation overflow"),
        "{out:?}"
    );
}

#[test]
fn next_integer_bases_run_and_build_without_expanding_legacy_sources() {
    let dir = Work::new();
    fs::write(
        dir.0.join("bases.dur"),
        "int main(){int[0x2] a=[0o2_5,0b10_101]; if (-0x8000_0000_0000_0000 != -9_223_372_036_854_775_808){return -1;} return a[0]+a[1];}",
    ).unwrap();
    ok(call(NEXT, &dir.0, &["check", "bases.dur"]), "OK");
    ok(call(NEXT, &dir.0, &["run", "bases.dur"]), "42");
    fs::write(
        dir.0.join("det-bases.dur"),
        "int main(){if(-0x8000_0000_0000_0000 != -9_223_372_036_854_775_808){return -1;} return 0o2_5+0b10_101;}",
    )
    .unwrap();
    ok(
        call(NEXT, &dir.0, &["check-deterministic", "det-bases.dur"]),
        "OK",
    );
    ok(
        call(NEXT, &dir.0, &["run-deterministic", "det-bases.dur"]),
        "42",
    );
    let out = format!("bases{}", std::env::consts::EXE_SUFFIX);
    let built = call(NEXT, &dir.0, &["build", "bases.dur", &out]);
    assert!(built.status.success(), "{built:?}");
    let result = Command::new(dir.0.join(out)).output().unwrap();
    ok(result, "42");

    for literal in ["0x2a", "0o52", "0b101010", "4_2"] {
        fs::write(
            dir.0.join("legacy.dur"),
            format!("int main(){{return {literal};}}"),
        )
        .unwrap();
        for (tool, args) in [
            (LEGACY, &["legacy.dur"][..]),
            (DUR, &["check", "legacy.dur"]),
            (DUR, &["check-flow", "legacy.dur"]),
            (DUR, &["check-loop", "legacy.dur"]),
            (DUR, &["check-transaction", "legacy.dur"]),
        ] {
            let rejected = call(tool, &dir.0, args);
            assert_eq!(
                rejected.status.code(),
                Some(1),
                "{literal} {args:?}: {rejected:?}"
            );
        }
    }
}
