#![forbid(unsafe_code)]

use durc::bytecode::{build_loop, build_transaction, verify_dur3, Dur3Result};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

#[test]
fn signed_relations_match_the_host_oracle_at_quotient_and_residue_boundaries() {
    type Case = (&'static str, fn(i64, i64) -> bool);
    let comparisons: [Case; 6] = [
        ("==", |a, b| a == b),
        ("!=", |a, b| a != b),
        ("<", |a, b| a < b),
        ("<=", |a, b| a <= b),
        (">", |a, b| a > b),
        (">=", |a, b| a >= b),
    ];
    let values = [
        i64::MIN,
        i64::MIN + 1,
        -3,
        -2,
        -1,
        0,
        1,
        2,
        3,
        i64::MAX - 1,
        i64::MAX,
    ];
    for (op, oracle) in comparisons {
        let wire = build_transaction(&format!(
            "int main(int x, int y) {{ if (x {op} y) {{ return 1; }} else {{ return 0; }} }}"
        ))
        .unwrap();
        let program = verify_dur3(&wire).unwrap();
        assert_eq!(program.state_slots(), 2);
        for x in values {
            for y in values {
                let input = [x, y];
                let out = program.execute_transaction(&input, 30).unwrap();
                assert_eq!(
                    out.result,
                    Dur3Result::Committed {
                        value: i64::from(oracle(x, y)),
                        state: input.into()
                    },
                    "{x} {op} {y}"
                );
            }
        }
        let mut seed = 0xffe6_7a93_112f_2df3_u64;
        for _ in 0..128 {
            seed = seed.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1);
            let x = seed as i64;
            let y = seed.rotate_left(17) as i64;
            let out = program.execute_transaction(&[x, y], 30).unwrap();
            assert!(
                matches!(out.result, Dur3Result::Committed { value, .. } if value == i64::from(oracle(x, y)))
            );
        }
    }
}

#[test]
fn comparisons_are_conditions_only_and_both_operands_are_checked() {
    for source in [
        "int main(int a, int b) { return a < b; }",
        "int main(mut int a, int b) { a = a < b; return a; }",
        "int main(int a, int b) { if (a < b < 9) {return 1;} return 0; }",
        "int main(int a, int b) { if ((a < b)) {return 1;} return 0; }",
        "int main(int a, int b) { if (a < true) {return 1;} return 0; }",
        "int main(int a, int b) { if (a < absent) {return 1;} return 0; }",
        "int main(int a, int b) { if (a ! b) {return 1;} return 0; }",
    ] {
        assert!(build_transaction(source).is_err(), "{source}");
    }
    assert!(build_loop("int main() { if (0 <= 1) {return 1;} return 0; }").is_err());
    let source = "int main(int a, int b) { if ((a+1)*2 == b-3) {return 1;} return 0; }";
    let p = verify_dur3(&build_transaction(source).unwrap()).unwrap();
    assert!(matches!(
        p.execute_transaction(&[4, 13], 30).unwrap().result,
        Dur3Result::Committed { value: 1, .. }
    ));
}

struct Folder(PathBuf);
impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-relations-{}-{}",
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
fn public_cli_checks_signed_loops_and_exact_rollback_before_comparison_finishes() {
    let dir = Folder::new();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .current_dir(&dir.0)
            .args(args)
            .output()
            .unwrap()
    };
    fs::write(dir.0.join("loop.dur"),
        "int main(mut int balance, int bound) { while (balance < bound) { balance = balance + 1; if (balance != bound) { continue; } break; } return balance; }")
        .unwrap();
    assert!(call(&["check-transaction", "loop.dur"]).status.success());
    assert!(call(&["build-transaction", "loop.dur", "loop.durb"])
        .status
        .success());
    assert!(call(&["make-dur3-state", "loop-in.d3s", "-3", "2"])
        .status
        .success());
    let committed = call(&["run-dur3-v1", "loop.durb", "loop-in.d3s", "loop-out.d3s"]);
    assert!(committed.status.success(), "{committed:?}");
    assert!(String::from_utf8_lossy(&committed.stdout).contains(r#""value":2"#));
    assert_eq!(
        fs::read(dir.0.join("loop-out.d3s")).unwrap(),
        b"D3S1\x02\0\0\0\x02\0\0\0\0\0\0\0\x02\0\0\0\0\0\0\0"
    );

    fs::write(
        dir.0.join("trap.dur"),
        "int main(mut int x, int y) { x = x + 1; if (1/0 < -y) { return 1; } else { return 2; } }",
    )
    .unwrap();
    assert!(call(&["build-transaction", "trap.dur", "trap.durb"])
        .status
        .success());
    assert!(call(&[
        "make-dur3-state",
        "trap-in.d3s",
        "40",
        "-9223372036854775808"
    ])
    .status
    .success());
    let original = fs::read(dir.0.join("trap-in.d3s")).unwrap();
    for (fuel, receipt) in [
        (
            "4",
            r#"{"profile":"dur3-transaction-v1","outcome":"rolled_back","trap":1,"pc":4,"offset":40,"fuel_used":4}"#,
        ),
        (
            "100",
            r#"{"profile":"dur3-transaction-v1","outcome":"rolled_back","trap":3,"pc":6,"offset":58,"fuel_used":7}"#,
        ),
    ] {
        let run = call(&[
            "run-dur3-v1",
            "trap.durb",
            "trap-in.d3s",
            "must-not-exist",
            "--fuel",
            fuel,
        ]);
        assert!(run.status.success(), "{run:?}");
        assert_eq!(String::from_utf8(run.stdout).unwrap().trim_end(), receipt);
        assert!(!dir.0.join("must-not-exist").exists());
    }
    assert_eq!(fs::read(dir.0.join("trap-in.d3s")).unwrap(), original);
}
