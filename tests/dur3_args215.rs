#![forbid(unsafe_code)]

use durc::bytecode::{
    build_transaction, encode_dur3_state, verify_dur3, Dur2Trap, Dur3ArgsError, Dur3Outcome,
    Dur3Result, DUR3_MAX_FUEL,
};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

const SOURCE: &str = "pure int twice(int n){return n+n;} int main(mut int balance,int delta){let int amount=twice(delta); balance=balance+amount; return amount+amount;}";

#[test]
fn separate_argument_api_keeps_only_the_prefix_and_checks_arity_and_fuel() {
    let code = build_transaction(SOURCE).unwrap();
    let p = verify_dur3(&code).unwrap();
    let state = [20];
    let arguments = [1];
    assert_eq!(
        p.execute_with_arguments(&state, &arguments, 7),
        Ok(Dur3Outcome {
            fuel_used: 7,
            result: Dur3Result::Committed {
                value: 4,
                state: vec![22]
            },
        })
    );
    assert_eq!(
        p.execute_with_arguments(&state, &arguments, 5),
        Ok(Dur3Outcome {
            fuel_used: 5,
            result: Dur3Result::RolledBack {
                code: Dur2Trap::FuelExhausted,
                pc: 5,
                offset: 45
            },
        })
    );
    assert_eq!(
        p.execute_with_arguments(&state, &arguments, DUR3_MAX_FUEL + 1),
        Err(Dur3ArgsError::FuelLimit)
    );
    assert_eq!(
        p.execute_with_arguments(&state, &[], 7),
        Err(Dur3ArgsError::SlotCount {
            expected: 2,
            state: 1,
            arguments: 0
        })
    );
    assert_eq!(
        p.execute_with_arguments(&state, &[1, 2], 7),
        Err(Dur3ArgsError::SlotCount {
            expected: 2,
            state: 1,
            arguments: 2
        })
    );
    assert_eq!(state, [20]);
    assert_eq!(arguments, [1]);
    // The existing reader still exposes the full original ABI state,
    // including the unchanged value that the new API treated as argument.
    assert_eq!(
        p.execute_transaction(&[20, 1], 7).unwrap().result,
        Dur3Result::Committed {
            value: 4,
            state: vec![22, 1]
        }
    );

    let arg_only = verify_dur3(&build_transaction("int main(int x){return x;}").unwrap()).unwrap();
    assert_eq!(
        arg_only
            .execute_with_arguments(&[], &[i64::MAX], 2)
            .unwrap()
            .result,
        Dur3Result::Committed {
            value: i64::MAX,
            state: Vec::new()
        }
    );
    assert_eq!(
        arg_only
            .execute_with_arguments(&[i64::MIN], &[], 2)
            .unwrap()
            .result,
        Dur3Result::Committed {
            value: i64::MIN,
            state: vec![i64::MIN]
        }
    );
}

#[test]
fn read_only_guard_is_static_even_for_identity_stores_and_dead_branches() {
    let identical = verify_dur3(
        &build_transaction("int main(int persisted, mut int arg){arg=arg;return arg;}").unwrap(),
    )
    .unwrap();
    for fuel in [0, 100] {
        assert_eq!(
            identical.execute_with_arguments(&[20], &[1], fuel),
            Err(Dur3ArgsError::ReadOnlyWrite {
                slot: 1,
                pc: 1,
                offset: 13
            })
        );
    }
    let dead = verify_dur3(
        &build_transaction("int main(int persisted, mut int arg){if(0){arg=arg+1;}return persisted;}")
            .unwrap(),
    )
    .unwrap();
    assert!(matches!(
        dead.execute_with_arguments(&[20], &[1], 100),
        Err(Dur3ArgsError::ReadOnlyWrite { slot: 1, .. })
    ));
    assert_eq!(
        dead.execute_transaction(&[20, 1], 100).unwrap().result,
        Dur3Result::Committed {
            value: 20,
            state: vec![20, 1]
        }
    );

    let formals = (0..256)
        .map(|i| format!("int p{i}"))
        .collect::<Vec<_>>()
        .join(",");
    let full =
        verify_dur3(&build_transaction(&format!("int main({formals}){{return p255;}}")).unwrap())
            .unwrap();
    let mut args = vec![0; 256];
    args[255] = i64::MIN;
    assert_eq!(
        full.execute_with_arguments(&[], &args, 2).unwrap().result,
        Dur3Result::Committed {
            value: i64::MIN,
            state: Vec::new()
        }
    );
    assert!(matches!(
        full.execute_with_arguments(&[9], &args, 2),
        Err(Dur3ArgsError::SlotCount {
            expected: 256,
            state: 1,
            arguments: 256
        })
    ));
}

struct Folder(PathBuf);
impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-readonly-args-{}-{}",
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
fn public_cli_has_exact_receipts_preserves_inputs_and_rejects_bypass_writes() {
    let dir = Folder::new();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .current_dir(&dir.0)
            .args(args)
            .output()
            .unwrap()
    };
    fs::write(dir.0.join("program.dur"), SOURCE).unwrap();
    assert!(call(&["build-transaction", "program.dur", "program.durb"])
        .status
        .success());
    let state = encode_dur3_state(&[20]).unwrap();
    let args = encode_dur3_state(&[1]).unwrap();
    fs::write(dir.0.join("state.d3s"), &state).unwrap();
    fs::write(dir.0.join("args.d3s"), &args).unwrap();
    fs::write(dir.0.join("long.d3s"), encode_dur3_state(&[1, 9]).unwrap()).unwrap();
    fs::write(dir.0.join("bad.d3s"), b"D3S1\x01\0\0\0").unwrap();
    let commit = call(&[
        "run-dur3-args-v1",
        "program.durb",
        "state.d3s",
        "args.d3s",
        "out",
    ]);
    assert!(commit.status.success(), "{commit:?}");
    assert_eq!(commit.stdout,
        b"{\"profile\":\"dur3-args-v1\",\"outcome\":\"committed\",\"value\":\"4\",\"fuel_used\":7}\n");
    let new_state = b"D3S1\x01\0\0\0\x16\0\0\0\0\0\0\0";
    assert_eq!(fs::read(dir.0.join("out")).unwrap(), new_state);

    for destination in ["out", "missing"] {
        let rollback = call(&[
            "run-dur3-args-v1",
            "program.durb",
            "state.d3s",
            "args.d3s",
            destination,
            "--fuel",
            "5",
        ]);
        assert!(rollback.status.success(), "{rollback:?}");
        assert_eq!(rollback.stdout,
            b"{\"profile\":\"dur3-args-v1\",\"outcome\":\"rolled_back\",\"trap\":1,\"pc\":5,\"offset\":45,\"fuel_used\":5}\n");
    }
    for (binary, arguments, output) in [
        ("program.durb", "args.d3s", "out"),
        ("program.durb", "bad.d3s", "missing"),
        ("program.durb", "long.d3s", "missing"),
    ] {
        let bad = call(&["run-dur3-args-v1", binary, "state.d3s", arguments, output]);
        assert_eq!(bad.status.code(), Some(1), "{bad:?}");
        assert!(bad.stdout.is_empty(), "{bad:?}");
    }

    fs::write(
        dir.0.join("attempt.dur"),
        "int main(int persisted,mut int arg){arg=arg; return persisted;}",
    )
    .unwrap();
    assert!(call(&["build-transaction", "attempt.dur", "attempt.durb"])
        .status
        .success());
    let blocked = call(&[
        "run-dur3-args-v1",
        "attempt.durb",
        "state.d3s",
        "args.d3s",
        "missing",
        "--fuel",
        "0",
    ]);
    assert_eq!(blocked.status.code(), Some(1), "{blocked:?}");
    assert!(blocked.stdout.is_empty());
    assert_eq!(
        String::from_utf8_lossy(&blocked.stderr).trim_end(),
        "DUR: read-only DUR3 argument slot 1 written at instruction 1, byte 13"
    );

    assert_eq!(fs::read(dir.0.join("state.d3s")).unwrap(), state);
    assert_eq!(fs::read(dir.0.join("args.d3s")).unwrap(), args);
    assert_eq!(fs::read(dir.0.join("out")).unwrap(), new_state);
    assert!(!dir.0.join("missing").exists());
}
