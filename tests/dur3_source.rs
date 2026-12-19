use durc::bytecode::{build_transaction, encode_dur3_state, verify_dur3, Dur2Trap, Dur3Result};
use std::fs;
use std::path::PathBuf;
use std::process::{Command, Output};
use std::time::{SystemTime, UNIX_EPOCH};

const ADD: &str =
    "int main(mut int balance, int delta) { balance = balance + delta; return balance; }";

#[test]
fn rejects_ambiguous_bindings_and_unsupported_source() {
    for (source, message) in [
        (
            "int main(int x, mut int x) { return x; }",
            "reserved or duplicate name",
        ),
        (
            "int main(int return) { return 1; }",
            "reserved or duplicate name",
        ),
        ("int main(int x,) { return x; }", "expected int type"),
        ("int main(bool x) { return x; }", "expected int type"),
        (
            "int main(int x) { x = 1; return x; }",
            "assignment to immutable local",
        ),
        (
            "int main(mut int x) { x = y; return x; }",
            "unknown variable",
        ),
        (
            "int main(mut int x) { { int y = x; } return x; }",
            "no local declarations in transaction profile",
        ),
        (
            "int main(int x) { if (x) { return 1; } }",
            "not all paths provably return",
        ),
        (
            "int main(int x) { return x; return 0; }",
            "unreachable source statement",
        ),
    ] {
        let error = build_transaction(source).expect_err(source);
        assert_eq!(error.message, message, "{source}");
    }
    assert!(durc::bytecode::build_loop(ADD).is_err());
    assert!(
        durc::lexer::lex(",").is_err(),
        "legacy lexer must not gain commas"
    );
}

#[test]
fn slot_arity_is_exact_including_unused_and_boundary_parameters() {
    let empty = build_transaction("int main() { return 7; }").unwrap();
    let empty = verify_dur3(&empty).unwrap();
    assert_eq!(empty.state_slots(), 0);
    assert!(empty.execute_transaction(&[1], 2).is_err());

    let parameters = (0..256)
        .map(|i| format!("int64 s{i}"))
        .collect::<Vec<_>>()
        .join(", ");
    let exact = build_transaction(&format!("int main({parameters}) {{ return s255; }}")).unwrap();
    let program = verify_dur3(&exact).unwrap();
    let mut seeded = vec![0_i64; 256];
    seeded[255] = -3;
    assert_eq!(
        program.execute_transaction(&seeded, 2).unwrap().result,
        Dur3Result::Committed {
            value: -3,
            state: seeded
        }
    );
    assert!(program.execute_transaction(&[0; 255], 2).is_err());
    assert_eq!(
        build_transaction(&format!(
            "int main({parameters}, int extra) {{ return extra; }}"
        ))
        .unwrap_err()
        .message,
        "transaction state slot limit"
    );
}

#[test]
fn loops_branch_and_checked_arithmetic_use_the_staged_slots() {
    let code = build_transaction(
        r#"
        int64 main(mut int n, mut int total, int sign) {
            while (n) {
                n = n - 1;
                if (n - 2) {
                    if (n) { total = total + sign; } else { break; }
                } else { continue; }
            }
            return -total;
        }
    "#,
    )
    .unwrap();
    let p = verify_dur3(&code).unwrap();
    let before = [4, 0, 3];
    assert_eq!(
        p.execute_transaction(&before, 100).unwrap().result,
        Dur3Result::Committed {
            value: -6,
            state: vec![0, 6, 3]
        }
    );
    let trap = verify_dur3(
        &build_transaction("int main(mut int x, int zero) { x = x + 1; return x / zero; }")
            .unwrap(),
    )
    .unwrap()
    .execute_transaction(&[41, 0], 100)
    .unwrap();
    assert!(matches!(
        trap.result,
        Dur3Result::RolledBack {
            code: Dur2Trap::DivisionByZero,
            ..
        }
    ));
}

struct Work(PathBuf);
impl Work {
    fn new() -> Self {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = std::env::temp_dir().join(format!("dur3-source-{}-{stamp}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn dur(&self, args: &[&str]) -> Output {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .args(args)
            .current_dir(&self.0)
            .output()
            .unwrap()
    }
    fn ok(&self, args: &[&str]) -> String {
        let out = self.dur(args);
        assert!(
            out.status.success(),
            "{args:?}: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        String::from_utf8(out.stdout).unwrap().trim().to_owned()
    }
}
impl Drop for Work {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn cli_compiles_to_the_verified_wire_and_replays_with_no_overwrite() {
    let w = Work::new();
    fs::write(w.0.join("add.dur"), ADD).unwrap();
    assert_eq!(w.ok(&["check-transaction", "add.dur"]), "OK");
    for out in ["one.durb", "two.durb"] {
        w.ok(&["build-transaction", "add.dur", out]);
    }
    let wire = fs::read(w.0.join("one.durb")).unwrap();
    assert_eq!(wire, fs::read(w.0.join("two.durb")).unwrap());
    assert_eq!(&wire[..8], b"DUR3\x02\0\0\0");
    assert!(!w.dur(&["verify", "one.durb"]).status.success());
    assert!(!w.dur(&["run-dur2-v1", "one.durb"]).status.success());
    let input = encode_dur3_state(&[40, 2]).unwrap();
    fs::write(w.0.join("in.d3s"), &input).unwrap();
    assert_eq!(
        w.ok(&[
            "run-dur3-v1",
            "one.durb",
            "in.d3s",
            "out.d3s",
            "--fuel",
            "6"
        ]),
        r#"{"profile":"dur3-transaction-v1","outcome":"committed","value":42,"fuel_used":6}"#
    );
    assert_eq!(
        fs::read(w.0.join("out.d3s")).unwrap(),
        encode_dur3_state(&[42, 2]).unwrap()
    );
    assert_eq!(
        w.ok(&[
            "run-dur3-v1",
            "one.durb",
            "in.d3s",
            "rolled.d3s",
            "--fuel",
            "5"
        ]),
        r#"{"profile":"dur3-transaction-v1","outcome":"rolled_back","trap":1,"pc":5,"offset":41,"fuel_used":5}"#
    );
    assert!(!w.0.join("rolled.d3s").exists());
    assert_eq!(fs::read(w.0.join("in.d3s")).unwrap(), input);
    fs::write(w.0.join("sentinel"), b"keep").unwrap();
    assert!(!w
        .dur(&["build-transaction", "add.dur", "sentinel"])
        .status
        .success());
    assert_eq!(fs::read(w.0.join("sentinel")).unwrap(), b"keep");
    fs::write(w.0.join("bad.dur"), "int main(int x) { x = 1; return x; }").unwrap();
    for args in [
        &["check-transaction", "bad.dur"][..],
        &["build-transaction", "bad.dur", "bad.durb"][..],
    ] {
        assert!(!w.dur(args).status.success());
    }
    assert!(!w.0.join("bad.durb").exists());
}
