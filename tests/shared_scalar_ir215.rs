#![forbid(unsafe_code)]

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let seq = NEXT.fetch_add(1, Ordering::Relaxed);
        let now = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir =
            std::env::temp_dir().join(format!("dur-shared-ir-{}-{now}-{seq}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        Self(dir)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli(op: &str, profile: Option<&str>, file: &Path) -> Output {
    let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    command.arg(op);
    if let Some(profile) = profile {
        command.args(["--profile", profile]);
    }
    if op.starts_with("check") || op.starts_with("emit-") {
        command.env("PATH", file.parent().unwrap().join("no-toolchain"));
    }
    command.arg(file).output().unwrap()
}

fn rust_body<'a>(rust: &'a str, symbol: &str) -> &'a str {
    let body = rust.split_once(&format!("fn {symbol}(")).unwrap().1;
    body.split_once("\n}\n").unwrap().0
}

/// General AST -> verified IR -> general AST in one native program. Force
/// the middle function to AST with a non-trapping floating-point comparison;
/// this leaves source statement charges and the observed results unchanged.
#[test]
fn mixed_native_calls_match_the_checked_ast_reference_in_every_profile() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    for (condition, outcome, expected) in [
        ("false", "return 40;", "42\n"),
        ("true", "return 1 / 0;", ""),
    ] {
        let source = format!(
            r#"
            int legacy(bool fail) {{
                float64 marker = 0.25;
                if (marker == 0.25) {{ {outcome} }}
                return 0;
            }}
            int scalar(bool flag) {{
                mut int n = 0;
                while (n < 5) {{
                    n += 1;
                    if (n == 4) {{ continue; }}
                    if (n == 5) {{ break; }}
                }}
                if (flag || !false) {{ return legacy(flag) + n - 3; }}
                return 0;
            }}
            int main() {{
                int[2] n = [0, 1];
                if (n[0] == 0) {{ return scalar({condition}); }}
                return 0;
            }}
        "#
        );
        fs::write(&main, &source).unwrap();
        fs::write(
            &reference,
            source.replace("flag || !false", "(0.25 == 0.25) && (flag || !false)"),
        )
        .unwrap();

        let generated = cli("emit-rust", None, &main);
        assert!(generated.status.success(), "{generated:?}");
        let mixed = String::from_utf8(generated.stdout).unwrap();
        assert!(rust_body(&mixed, "dur_fn_7363616c6172").contains("enum DurBlock")); // scalar
        assert!(!rust_body(&mixed, "dur_fn_6c6567616379").contains("enum DurBlock")); // legacy
        assert!(!rust_body(&mixed, "dur_fn_6d61696e").contains("enum DurBlock")); // main
        let reference_rust = cli("emit-rust", None, &reference);
        assert!(reference_rust.status.success(), "{reference_rust:?}");
        assert!(!String::from_utf8(reference_rust.stdout)
            .unwrap()
            .contains("enum DurBlock"));
        let deterministic = cli("emit-rust-deterministic", None, &main);
        assert_eq!(deterministic.status.code(), Some(1));
        assert!(deterministic.stdout.is_empty());

        for profile in ["debug", "speed", "size"] {
            let actual = cli("run", Some(profile), &main);
            let legacy = cli("run", Some(profile), &reference);
            let code = if condition == "false" { 0 } else { 1 };
            assert_eq!(actual.status.code(), Some(code), "{actual:?}");
            assert_eq!(actual.status, legacy.status, "{legacy:?}");
            assert_eq!(actual.stdout, legacy.stdout);
            assert_eq!(actual.stdout, expected.as_bytes());
            assert_eq!(actual.stderr, legacy.stderr);
            if code == 0 {
                assert!(actual.stderr.is_empty());
            } else {
                assert_eq!(
                    String::from_utf8_lossy(&actual.stderr).lines().next(),
                    Some("DUR: arithmetic trap: division by zero")
                );
            }
        }
    }
}

#[test]
fn common_scalar_build_and_legacy_ast_agree_on_exact_runtime_fuel() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    for (return_stmt, status) in [("{return n;}", 0), ("{{return n;}}", 1)] {
        let source =
            format!("int main() {{ mut int n=0; while(n < 499997) {{ n += 1; }} {return_stmt} }}");
        fs::write(&main, &source).unwrap();
        fs::write(
            &reference,
            source.replace("n < 499997", "(0.25 == 0.25) && n < 499997"),
        )
        .unwrap();
        let mixed = cli("run", Some("speed"), &main);
        let deterministic = cli("run-deterministic", Some("speed"), &main);
        let legacy = cli("run", Some("speed"), &reference);
        assert_eq!(mixed.stderr, deterministic.stderr);
        assert_eq!(mixed.stderr, legacy.stderr);
        let expected = if status == 0 {
            &b"499997\n"[..]
        } else {
            &b""[..]
        };
        for out in [&mixed, &deterministic, &legacy] {
            assert_eq!(out.status.code(), Some(status), "{out:?}");
            assert_eq!(out.stdout, expected, "{out:?}");
            if status != 0 {
                assert_eq!(
                    String::from_utf8_lossy(&out.stderr).lines().next(),
                    Some("DUR: execution limit: statement and loop budget exhausted")
                );
            }
        }
    }
}
