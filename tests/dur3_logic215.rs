#![forbid(unsafe_code)]

use durc::bytecode::{build_loop, build_transaction, verify_dur3, Dur3Result};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

#[test]
fn boolean_composition_matches_truth_tables_and_signed_oracles() {
    type Case = (&'static str, fn(i64, i64, i64) -> bool);
    let cases: [Case; 9] = [
        ("a || b && c", |a, b, c| a != 0 || (b != 0 && c != 0)),
        ("(a || b) && c", |a, b, c| (a != 0 || b != 0) && c != 0),
        ("!(a) && b || c", |a, b, c| (a == 0 && b != 0) || c != 0),
        ("!(a || (!(b) && c))", |a, b, c| {
            !(a != 0 || (b == 0 && c != 0))
        }),
        ("!(a) || !(b) && !(c)", |a, b, c| {
            a == 0 || (b == 0 && c == 0)
        }),
        ("a < b && (b <= c || c == a)", |a, b, c| {
            a < b && (b <= c || c == a)
        }),
        ("(a + 0) < b && !(c > (a * 1))", |a, b, c| a < b && c <= a),
        ("false || a && true", |a, _, _| a != 0),
        ("!(true && false) && (a || !(b))", |a, b, _| {
            a != 0 || b == 0
        }),
    ];
    let values = [i64::MIN, -1, 0, 1, i64::MAX];
    for (condition, expected) in cases {
        let wire = build_transaction(&format!(
            "int main(int a, int b, int c) {{ if ({condition}) {{ return 1; }} else {{ return 0; }} }}"
        )).unwrap();
        let program = verify_dur3(&wire).unwrap();
        assert_eq!(program.state_slots(), 3);
        for a in values {
            for b in values {
                for c in values {
                    let snapshot = [a, b, c];
                    let result = program.execute_transaction(&snapshot, 120).unwrap().result;
                    assert_eq!(
                        result,
                        Dur3Result::Committed {
                            value: i64::from(expected(a, b, c)),
                            state: snapshot.into()
                        },
                        "{a},{b},{c}: {condition}"
                    );
                }
            }
        }
    }
}

#[test]
fn rejects_boolean_values_shallow_bad_syntax_and_unchecked_skipped_operands() {
    for source in [
        "int main(int x){ return x && 1; }",
        "int main(){ return true; }",
        "int main(int x){ if (x + true) { return 1; } return 0; }",
        "int main(mut int x){ x = x || 1; return x; }",
        "int main(int x){ if (!x || x) { return 1; } return 0; }",
        "int main(int x){ if (x & 1) { return 1; } return 0; }",
        "int main(int x){ if (x || ) { return 1; } return 0; }",
        "int main(int x){ if (|| x) { return 1; } return 0; }",
        "int main(int x){ if (true && (x || )) { return 1; } return 0; }",
        "int main(){ if (true || missing) { return 1; } return 0; }",
        "int main(){ if (false && (1 == 2 == 3)) { return 1; } return 0; }",
    ] {
        assert!(build_transaction(source).is_err(), "{source}");
    }
    assert!(build_loop("int main() { if (0 || 1) {return 1;} return 0; }").is_err());
    let deep = format!(
        "int main(){{if({}true{}){{return 1;}} return 0;}}",
        "(".repeat(65),
        ")".repeat(65)
    );
    assert_eq!(
        build_transaction(&deep).unwrap_err().message,
        "condition nesting limit"
    );
    let long = (0..1000).map(|_| "true").collect::<Vec<_>>().join(" && ");
    let wire =
        build_transaction(&format!("int main(){{if({long}){{return 1;}} return 0;}}")).unwrap();
    let result = verify_dur3(&wire)
        .unwrap()
        .execute_transaction(&[], 3000)
        .unwrap()
        .result;
    assert_eq!(
        result,
        Dur3Result::Committed {
            value: 1,
            state: Vec::new()
        }
    );
}

struct Folder(PathBuf);
impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-short-circuit-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
                Err(e) => panic!("test directory: {e}"),
            }
        }
    }
}
impl Drop for Folder {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn cli_short_circuit_skips_traps_and_fuel_and_evaluated_traps_roll_back() {
    let dir = Folder::new();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .current_dir(&dir.0)
            .args(args)
            .output()
            .unwrap()
    };
    fs::write(
        dir.0.join("logic.dur"),
        "int main(mut int x, int gate) { x = x + 1; if (gate && 1/0) { return 11; } return x; }",
    )
    .unwrap();
    assert!(call(&["check-transaction", "logic.dur"]).status.success());
    assert!(call(&["build-transaction", "logic.dur", "logic.durb"])
        .status
        .success());
    assert!(call(&["make-dur3-state", "short.d3s", "41", "0"])
        .status
        .success());
    assert!(call(&["make-dur3-state", "eval.d3s", "41", "1"])
        .status
        .success());
    let input_before = fs::read(dir.0.join("eval.d3s")).unwrap();
    let commit = call(&["run-dur3-v1", "logic.durb", "short.d3s", "changed"]);
    assert!(commit.status.success(), "{commit:?}");
    assert_eq!(commit.stdout,
        b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"committed\",\"value\":42,\"fuel_used\":8}\n");
    assert_eq!(
        fs::read(dir.0.join("changed")).unwrap(),
        b"D3S1\x02\0\0\0\x2a\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0"
    );
    for (fuel, receipt) in [
        (
            "4",
            r#"{"profile":"dur3-transaction-v1","outcome":"rolled_back","trap":1,"pc":4,"offset":40,"fuel_used":4}"#,
        ),
        (
            "100",
            r#"{"profile":"dur3-transaction-v1","outcome":"rolled_back","trap":3,"pc":8,"offset":72,"fuel_used":9}"#,
        ),
    ] {
        let run = call(&[
            "run-dur3-v1",
            "logic.durb",
            "eval.d3s",
            "missing",
            "--fuel",
            fuel,
        ]);
        assert!(run.status.success(), "{run:?}");
        assert_eq!(String::from_utf8(run.stdout).unwrap().trim_end(), receipt);
        assert!(!dir.0.join("missing").exists());
    }
    assert_eq!(fs::read(dir.0.join("eval.d3s")).unwrap(), input_before);

    fs::write(
        dir.0.join("loop.dur"),
        "int main(mut int x) { while (x > 0 && !(x >= 4)) { x = x - 1; } return x; }",
    )
    .unwrap();
    assert!(call(&["build-transaction", "loop.dur", "loop.durb"])
        .status
        .success());
    assert!(call(&["make-dur3-state", "loop.d3s", "3"]).status.success());
    let run = call(&["run-dur3-v1", "loop.durb", "loop.d3s", "zero.d3s"]);
    assert!(run.status.success(), "{run:?}");
    assert_eq!(
        fs::read(dir.0.join("zero.d3s")).unwrap(),
        b"D3S1\x01\0\0\0\0\0\0\0\0\0\0\0"
    );

    fs::write(
        dir.0.join("bad.dur"),
        "int main(){if(true || absent){return 1;}return 0;}",
    )
    .unwrap();
    let reject = call(&["build-transaction", "bad.dur", "bad.durb"]);
    assert_eq!(reject.status.code(), Some(1));
    assert!(reject.stdout.is_empty());
    assert!(!dir.0.join("bad.durb").exists());
}
