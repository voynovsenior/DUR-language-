#![forbid(unsafe_code)]

use durc::next::{check, check_deterministic};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

const PURE: &str = r#"
int total(int n) { if (n > 1) { return total(n - 1) + n; } return n; }
int main() {
    bool ready = total(4) == 10;
    mut int i = 0;
    mut int sum = 0;
    while (ready && i < 10) {
        i += 1;
        if (i % 2 == 0) { continue; }
        sum += i;
        if (i == 9) { break; }
    }
    return sum + 17;
}
"#;

#[test]
fn admits_pure_typed_scalar_programs_without_running_them() {
    assert!(check_deterministic(PURE).is_ok());
    // An arithmetic trap or unreachable loop isn't a statically visible
    // external effect. This subcommand must not execute either of them.
    assert!(check_deterministic("int main() { return 1 / 0; }").is_ok());
    assert!(check_deterministic("int main() { while (true) {} return 0; }").is_ok());
}

#[test]
fn rejects_effectful_and_unsupported_constructs_after_normal_check() {
    for (program, expected) in [
        (
            "int main() { if (0.25 < 0.5) { return 1; } return 0; }",
            "Float literals",
        ),
        (
            "float64 dead(float64 x) { return x; } int main() { return 42; }",
            "must use int or bool",
        ),
        (
            "int main() { float64 local = 1.5; return 42; }",
            "binding type",
        ),
        (
            "int hidden() { return print_text(\"never execute\"); } int main() { if (false) { return hidden(); } return 42; }",
            "host/runtime call 'print_text'",
        ),
        (
            "int main() { if (false && store_exists(\"file\")) { return 0; } return 42; }",
            "host/runtime call 'store_exists'",
        ),
        (
            "int main() { int[2] xs = [1, 2]; return xs[0]; }",
            "binding type",
        ),
        (
            "struct Num { int x; } int main() { return 42; }",
            "struct declarations",
        ),
        (
            "trait Marker {} int main() { return 42; }",
            "trait declarations",
        ),
        (
            "T identity<T>(T value) { return value; } int main() { return identity(42); }",
            "generic functions",
        ),
        (
            "int main() { own Bytes owner = own_bytes(bytes_from_hex(\"2a\")); return 42; }",
            "binding type",
        ),
    ] {
        check(program).unwrap_or_else(|error| panic!("normal check should accept: {error}"));
        let error = check_deterministic(program).unwrap_err();
        assert!(
            error.contains("deterministic profile:") && error.contains(expected),
            "{error:?} lacked {expected:?}"
        );
    }
    assert!(check_deterministic("int main() { return true + false; }").is_err());
}

struct TempDir(PathBuf);

impl TempDir {
    fn create() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        static SEQUENCE: AtomicU64 = AtomicU64::new(0);
        // System clocks can return the same timestamp for parallel tests.
        let sequence = SEQUENCE.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!(
            "dur-deterministic-{}-{nonce}-{sequence}",
            std::process::id()
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli(command: &str, path: &Path) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
        // These commands must work without cargo, rustc or a compiled program.
        .env("PATH", path.parent().unwrap().join("no-tools"))
        .arg(command)
        .arg(path)
        .output()
        .unwrap()
}

#[test]
fn real_cli_validates_the_whole_project_without_host_tools() {
    let dir = TempDir::create();
    let main = dir.0.join("main.dur");
    let helper = dir.0.join("helper.dur");
    fs::write(&main, "import helper; int main() { return value(); }").unwrap();
    fs::write(&helper, "module helper; int value() { return 42; }").unwrap();

    let accepted = cli("check-deterministic", &main);
    assert!(accepted.status.success(), "{accepted:?}");
    assert_eq!(accepted.stdout, b"OK\n");

    fs::write(
        &helper,
        "module helper; int unused() { return print_text(\"never execute\"); } int value() { return 42; }",
    )
    .unwrap();
    assert!(cli("check", &main).status.success());
    let rejected = cli("check-deterministic", &main);
    assert_eq!(rejected.status.code(), Some(1));
    assert!(rejected.stdout.is_empty());
    assert!(String::from_utf8_lossy(&rejected.stderr)
        .contains("deterministic profile: unused: host/runtime call 'print_text'"));
}

#[test]
fn checked_emission_and_build_fail_before_backend_for_imported_effects() {
    let dir = TempDir::create();
    let main = dir.0.join("main.dur");
    let helper = dir.0.join("helper.dur");
    let binary = dir.0.join("forbidden.exe");
    fs::write(&main, "import helper; int main() { return value(); }").unwrap();
    fs::write(
        &helper,
        "module helper; int value() { return 42; } int unused() { return print_text(\"never execute\"); }",
    )
    .unwrap();
    assert!(cli("check", &main).status.success());
    for operation in ["emit-rust-deterministic", "run-deterministic"] {
        let rejected = cli(operation, &main);
        assert!(rejected.stdout.is_empty(), "{rejected:?}");
        assert_eq!(rejected.status.code(), Some(1));
        assert!(String::from_utf8_lossy(&rejected.stderr)
            .contains("deterministic profile: unused: host/runtime call 'print_text'"));
    }
    let rejected = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .env("PATH", dir.0.join("no-tools"))
        .arg("build-deterministic")
        .arg(&main)
        .arg(&binary)
        .output()
        .unwrap();
    assert_eq!(rejected.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&rejected.stderr).contains("deterministic profile:"));
    assert!(!binary.exists());
}

#[test]
fn deterministic_native_build_and_package_replay_agree_across_profiles() {
    let dir = TempDir::create();
    let fixture = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/deterministic-ledger214");
    let entry = fixture.join("main.dur");
    let code = cli("emit-rust-deterministic", &entry);
    assert!(code.status.success(), "{code:?}");
    assert!(!String::from_utf8_lossy(&code.stdout).contains("mod dur_host"));
    let binary = dir.0.join("ledger.exe");
    let built = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["build-deterministic", "--profile", "size"])
        .arg(&entry)
        .arg(&binary)
        .output()
        .unwrap();
    assert!(built.status.success(), "{built:?}");
    let size = Command::new(&binary).output().unwrap();
    assert!(size.status.success(), "{size:?}");
    assert_eq!(String::from_utf8_lossy(&size.stdout).trim_end(), "4258");
    for profile in ["debug", "speed"] {
        let output = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .args(["package", "run-deterministic", "--profile", profile])
            .arg(&fixture)
            .output()
            .unwrap();
        assert!(output.status.success(), "{output:?}");
        assert_eq!(output.stdout, size.stdout);
    }
}

#[test]
fn deterministic_native_overflow_and_fuel_are_controlled_failures() {
    let dir = TempDir::create();
    let overflow = dir.0.join("overflow.dur");
    let endless = dir.0.join("endless.dur");
    fs::write(&overflow, "int main() { return 9223372036854775807 + 1; }").unwrap();
    fs::write(&endless, "int main() { while (true) {} return 0; }").unwrap();
    for (path, profiles, expected) in [
        (
            &overflow,
            &["debug", "speed", "size"][..],
            "addition overflow",
        ),
        (
            &endless,
            &["speed"][..],
            "statement and loop budget exhausted",
        ),
    ] {
        for profile in profiles {
            let result = Command::new(env!("CARGO_BIN_EXE_dur-next"))
                .args(["run-deterministic", "--profile", profile])
                .arg(path)
                .output()
                .unwrap();
            assert_eq!(result.status.code(), Some(1), "{path:?}: {result:?}");
            assert!(result.stdout.is_empty(), "{result:?}");
            assert!(
                String::from_utf8_lossy(&result.stderr).contains(expected),
                "{profile}: {result:?}"
            );
        }
    }
}

#[test]
fn scoped_transitive_effects_and_pure_replay_agree_at_user_entrypoints() {
    let dir = TempDir::create();
    let entry = dir.0.join("main.dur");
    let lib = dir.0.join("lib");
    fs::create_dir(&lib).unwrap();
    let base = lib.join("base.dur");
    fs::write(
        &entry,
        "module app scoped; import lib.front; int main() { return lib.front.value(8); }",
    )
    .unwrap();
    fs::write(
        lib.join("front.dur"),
        "module lib.front; import lib.base; pub int value(int n) { return lib.base.inner(n) + 6; }",
    )
    .unwrap();
    fs::write(&base, "module lib.base; pub int inner(int n) { if (n <= 0) {return 0;} if (false && (1 / 0 == 0)) {return 0;} return n + inner(n-1); }").unwrap();
    for op in ["check", "check-deterministic"] {
        let out = cli(op, &entry);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"OK\n");
    }
    for profile in ["debug", "speed", "size"] {
        for op in ["run", "run-deterministic"] {
            let out = Command::new(env!("CARGO_BIN_EXE_dur-next"))
                .args([op, "--profile", profile])
                .arg(&entry)
                .output()
                .unwrap();
            assert!(out.status.success(), "{op} {profile}: {out:?}");
            assert_eq!(out.stdout, b"42\n");
        }
    }
    for expr in [
        "store_exists(\"never-read\")",
        "false && store_exists(\"never-read\")",
    ] {
        fs::write(&base,format!("module lib.base; bool leaf() {{return {expr};}} pub int inner(int n) {{if (leaf()) {{return 0;}} return n;}}")).unwrap();
        assert!(cli("check", &entry).status.success());
        let target = dir.0.join("must-not-exist.exe");
        for op in [
            "check-deterministic",
            "emit-rust-deterministic",
            "build-deterministic",
            "run-deterministic",
        ] {
            let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
            command
                .env("PATH", dir.0.join("no-tools"))
                .arg(op)
                .arg(&entry);
            if op == "build-deterministic" {
                command.arg(&target);
            }
            let out = command.output().unwrap();
            assert_eq!(out.status.code(), Some(1), "{op}: {out:?}");
            assert!(out.stdout.is_empty(), "{op}: {out:?}");
            assert!(
                String::from_utf8_lossy(&out.stderr).contains("host/runtime call 'store_exists'"),
                "{op}: {out:?}"
            );
            assert!(!target.exists());
        }
    }
}

#[test]
fn verified_block_emitter_preserves_values_and_typed_payloads() {
    let dir = TempDir::create();
    let main = dir.0.join("main.dur");
    fs::write(
        &main,
        r#"
          int fail() { return 1 / 0; }
          int choose(int first, bool pick, int last) {
              if (pick) { return first + last; } else { return 0; }
          }
          int main() {
              mut int n = 1;
              {
                  int n = -9223372036854775807 - 1;
                  if (n + 1 == 0) { return 7; }
              }
              return choose(n + 19, (true || fail() == 0) && !false, 22);
          }
        "#,
    )
    .unwrap();
    let run = |op| {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .args([op, "--profile", "debug"])
            .arg(&main)
            .output()
            .unwrap()
    };
    for op in ["run", "run-deterministic"] {
        let out = run(op);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"42\n");
    }
    let generated = cli("emit-rust-deterministic", &main);
    assert!(generated.status.success(), "{generated:?}");
    assert_eq!(
        generated.stdout,
        cli("emit-rust-deterministic", &main).stdout
    );
    let rust = String::from_utf8(generated.stdout).unwrap();
    assert!(rust.contains("enum DurBlock"));
    assert!(rust.contains("(i64, bool)"));
    assert!(rust.contains("9223372036854775807i64"));
    assert!(rust.contains("dur_ir_fn_"));
    assert!(!rust.contains("mod dur_host"));
    let plain = cli("emit-rust", &main);
    assert!(plain.status.success());
    let rust = String::from_utf8(plain.stdout).unwrap();
    assert!(rust.contains("enum DurBlock"));
    assert!(rust.contains("fn dur_fn_6d61696e(")); // shared general ABI: main
    assert!(!rust.contains("dur_ir_fn_")); // deterministic-only numbering
}

#[test]
fn verified_backend_preserves_trap_order_and_exact_native_budget_edges() {
    let dir = TempDir::create();
    let main = dir.0.join("main.dur");
    for (source, stdout, error) in [
        (
            "int add(int a, int b) { return a + b; } int main() { return add(1 / 0, 9223372036854775807 + 1); }",
            "",
            Some("DUR: arithmetic trap: division by zero\n"),
        ),
        // entry, let, while, 499997 tests and increments, final false test,
        // block and return add up to precisely 1,000,000 ticks.
        (
            "int main() { mut int n = 0; while (n < 499997) { n += 1; } { return n; } }",
            "499997\n",
            None,
        ),
        (
            "int main() { mut int n = 0; while (n < 499997) { n += 1; } { { return n; } } }",
            "",
            Some("DUR: execution limit: statement and loop budget exhausted\n"),
        ),
        (
            "int depth(int n) { if (n == 0) { return 42; } return depth(n - 1); } int main() { return depth(126); }",
            "42\n",
            None,
        ),
        (
            "int depth(int n) { if (n == 0) { return 42; } return depth(n - 1); } int main() { return depth(127); }",
            "",
            Some("DUR: execution limit: call depth exceeded\n"),
        ),
    ] {
        fs::write(&main, source).unwrap();
        for op in ["run", "run-deterministic"] {
            let out = Command::new(env!("CARGO_BIN_EXE_dur-next"))
                .args([op, "--profile", "speed"])
                .arg(&main)
                .output()
                .unwrap();
            assert_eq!(out.status.code(), Some(i32::from(error.is_some())), "{op}: {out:?}");
            assert_eq!(out.stdout, stdout.as_bytes(), "{op}: {out:?}");
            if let Some(error) = error {
                let stderr = String::from_utf8_lossy(&out.stderr);
                assert!(stderr.lines().any(|line| line == error.trim_end()), "{op}: {stderr}");
            }
        }
    }
}

#[test]
fn explicit_wrapping_arithmetic_is_pure_and_native_at_all_boundaries() {
    let dir = TempDir::create();
    let main = dir.0.join("wrapping.dur");
    let source = r#"
        pure int usable(int x) { return wrapping_add(x, 2); }
        int main() {
            if (wrapping_add(9223372036854775807, 1) != -9223372036854775808) {return 1;}
            if (wrapping_sub(-9223372036854775808, 1) != 9223372036854775807) {return 2;}
            if (wrapping_mul(-9223372036854775808, -1) != -9223372036854775808) {return 3;}
            return usable(wrapping_mul(5, 8));
        }
    "#;
    assert!(check_deterministic(source).is_ok());
    fs::write(&main, source).unwrap();
    let emitted = cli("emit-rust-deterministic", &main);
    assert!(emitted.status.success(), "{emitted:?}");
    let rendered = String::from_utf8(emitted.stdout).unwrap();
    assert!(rendered.contains("i64::wrapping_add("));
    assert!(rendered.contains("i64::wrapping_sub("));
    assert!(rendered.contains("i64::wrapping_mul("));
    for operation in ["run", "run-deterministic"] {
        let run = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg(operation)
            .arg(&main)
            .output()
            .unwrap();
        assert!(run.status.success(), "{run:?}");
        assert_eq!(run.stdout, b"42\n");
    }
    for (expr, diagnostic) in [
        ("wrapping_add(1)", "wrong number of arguments for wrapping_add"),
        ("wrapping_sub(1.0, 1)", "wrapping_sub argument 1"),
        ("wrapping_mul(1, true)", "wrapping_mul argument 2"),
    ] {
        let message = check(&format!("int main(){{return {expr};}}")).unwrap_err();
        assert!(message.contains(diagnostic), "{message:?}");
    }
}
