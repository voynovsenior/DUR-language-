#![forbid(unsafe_code)]

use durc::bytecode::{build_loop, build_transaction, verify_dur3, Dur3Result};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

#[test]
fn signed_comparisons_materialize_canonical_bits_at_all_boundaries() {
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
        -2,
        -1,
        0,
        1,
        2,
        i64::MAX - 1,
        i64::MAX,
    ];
    for (op, oracle) in comparisons {
        let wire = build_transaction(&format!(
            "int main(int a,int b){{let bool flag=a {op} b;let bool copy=flag;let bool inverted=!(copy); \
             if(copy && inverted){{return -1;}} if(!(copy) && !(inverted)){{return -2;}} \
             if(copy){{return 1;}} return 0;}}"
        )).unwrap();
        let p = verify_dur3(&wire).unwrap();
        assert_eq!(p.state_slots(), 2);
        for a in values {
            for b in values {
                let state = [a, b];
                assert_eq!(
                    p.execute_transaction(&state, 150).unwrap().result,
                    Dur3Result::Committed {
                        value: i64::from(oracle(a, b)),
                        state: state.into()
                    },
                    "{a} {op} {b}"
                );
            }
        }
    }
}

#[test]
fn checks_type_boundaries_scope_and_definite_initialization() {
    for source in [
        "int main(){let bool b=1;return 0;}",
        "int main(int value){let bool b=value;return 0;}",
        "int main(){let bool b=b;return 0;}",
        "int main(){let bool b=true&&false;return 0;}",
        "int main(){let bool b=!(true||false);return 0;}",
        "int main(){let bool b=true;return b;}",
        "int main(){let bool b=true;let int n=b;return n;}",
        "int main(mut int x){let bool b=true;x=b;return x;}",
        "int main(){let bool b=true;b=false;return 0;}",
        "int main(){let bool b=true;if(b==1){return 1;}return 0;}",
        "pure int id(int x){return x;} int main(){let bool b=true;return id(b);}",
        "int main(){if(1){let bool hidden=true;}if(hidden){return 1;}return 0;}",
        "int main(){let bool a=true;let bool a=false;return 0;}",
        "int main(bool b){if(b){return 1;}return 0;}",
    ] {
        assert!(build_transaction(source).is_err(), "{source}");
    }
    assert!(build_loop("int main(){let bool b=true;if(b){return 1;}return 0;}").is_err());
    let defs = (0..64)
        .map(|i| format!("let bool b{i}=true;"))
        .collect::<String>();
    assert!(build_transaction(&format!("int main(){{{defs} return 0;}}")).is_ok());
    let over = format!("int main(){{{defs} let int shared_limit=0;return shared_limit;}}");
    assert_eq!(
        build_transaction(&over).unwrap_err().message,
        "transaction local declaration limit"
    );

    let while_p = verify_dur3(&build_transaction(
        "int main(mut int x,mut int n){while(x<3){let bool even=x%2==0;x=x+1;if(even){n=n+1;}}return n;}"
    ).unwrap()).unwrap();
    assert_eq!(
        while_p.execute_transaction(&[-4, 0], 1500).unwrap().result,
        Dur3Result::Committed {
            value: 4,
            state: vec![3, 4]
        }
    );

    let shadow_p = verify_dur3(&build_transaction(
        "int main(mut int x){let bool b=true;{let bool b=!(b);if(b){x=1;}}if(b){return 42;}return 0;}"
    ).unwrap()).unwrap();
    assert_eq!(
        shadow_p.execute_transaction(&[0], 100).unwrap().result,
        Dur3Result::Committed {
            value: 42,
            state: vec![0]
        }
    );
}

struct Folder(PathBuf);
impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-bool-local-{}-{}",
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
fn public_cli_proves_short_circuit_and_exact_rollback_with_cached_bool() {
    let dir = Folder::new();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .current_dir(&dir.0)
            .args(args)
            .output()
            .unwrap()
    };
    fs::write(dir.0.join("bool.dur"),
        "int main(mut int mark,int delta){mark=mark+1;let bool guard=delta<0;let bool alias=guard;if(alias&&1/0){return 1;}return mark;}")
        .unwrap();
    assert!(call(&["check-transaction", "bool.dur"]).status.success());
    assert!(call(&["build-transaction", "bool.dur", "bool.durb"])
        .status
        .success());
    assert_eq!(
        &fs::read(dir.0.join("bool.durb")).unwrap()[..8],
        b"DUR3\x02\0\0\0"
    );
    assert!(call(&["make-dur3-state", "short.d3s", "41", "0"])
        .status
        .success());
    assert!(call(&["make-dur3-state", "eval.d3s", "41", "-1"])
        .status
        .success());
    let original = fs::read(dir.0.join("eval.d3s")).unwrap();
    let commit = call(&["run-dur3-v1", "bool.durb", "short.d3s", "out"]);
    assert!(commit.status.success(), "{commit:?}");
    assert_eq!(commit.stdout,
        b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"committed\",\"value\":42,\"fuel_used\":53}\n");
    let expected = b"D3S1\x02\0\0\0\x2a\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0";
    assert_eq!(fs::read(dir.0.join("out")).unwrap(), expected);

    for (fuel, receipt) in [
        (
            "4",
            r#"{"profile":"dur3-transaction-v1","outcome":"rolled_back","trap":1,"pc":4,"offset":40,"fuel_used":4}"#,
        ),
        (
            "100",
            r#"{"profile":"dur3-transaction-v1","outcome":"rolled_back","trap":3,"pc":53,"offset":469,"fuel_used":54}"#,
        ),
    ] {
        let run = call(&[
            "run-dur3-v1",
            "bool.durb",
            "eval.d3s",
            "never",
            "--fuel",
            fuel,
        ]);
        assert!(run.status.success(), "{run:?}");
        assert_eq!(String::from_utf8_lossy(&run.stdout).trim_end(), receipt);
        assert!(!dir.0.join("never").exists());
    }
    assert_eq!(fs::read(dir.0.join("eval.d3s")).unwrap(), original);
    assert_eq!(fs::read(dir.0.join("out")).unwrap(), expected);
    fs::write(
        dir.0.join("bad.dur"),
        "int main(){let bool v=true || false;return 0;}",
    )
    .unwrap();
    let reject = call(&["build-transaction", "bad.dur", "bad.durb"]);
    assert_eq!(reject.status.code(), Some(1));
    assert!(reject.stdout.is_empty());
    assert!(String::from_utf8_lossy(&reject.stderr)
        .contains("Boolean initializer does not support && or ||"));
    assert!(!dir.0.join("bad.durb").exists());
}
