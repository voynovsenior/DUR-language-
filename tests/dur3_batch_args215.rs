#![forbid(unsafe_code)]

use durc::bytecode::{
    build_transaction, encode_dur3_batch, encode_dur3_state, verify_dur3_batch, Dur2Trap,
    Dur3BatchArgsError, Dur3BatchOutcome, Dur3BatchResult,
};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

const ADD: &str = "int main(mut int balance,int delta){balance=balance+delta;return balance;}";
const MUL: &str = "int main(mut int balance,int delta){balance=balance*delta;return balance;}";
const TOUCH: &str = "int main(int balance,mut int delta){delta=delta;return balance;}";
const DEAD_TOUCH: &str =
    "int main(int balance,mut int delta){if(0){delta=delta+1;}return balance;}";

#[test]
fn shared_arguments_are_read_from_same_suffix_and_commit_only_prefix() {
    let a = build_transaction(ADD).unwrap();
    let b = build_transaction(MUL).unwrap();
    let batch = verify_dur3_batch(&encode_dur3_batch(&[(6, &a), (6, &b)]).unwrap()).unwrap();
    let trapping = verify_dur3_batch(&encode_dur3_batch(&[(6, &a), (5, &b)]).unwrap()).unwrap();
    let original = [20];
    for arg in [-2, 0, 1, 2, 19] {
        let arguments = [arg];
        let expected = (20 + arg) * arg;
        assert_eq!(
            batch.execute_with_arguments(&original, &arguments),
            Ok(Dur3BatchOutcome {
                fuel_used: 12,
                result: Dur3BatchResult::Committed {
                    value: expected,
                    state: vec![expected]
                }
            })
        );
        assert_eq!(
            batch.execute_transaction(&[20, arg]).unwrap().result,
            Dur3BatchResult::Committed {
                value: expected,
                state: vec![expected, arg]
            }
        );
        assert_eq!(
            trapping.execute_with_arguments(&original, &arguments),
            Ok(Dur3BatchOutcome {
                fuel_used: 11,
                result: Dur3BatchResult::RolledBack {
                    step: 1,
                    code: Dur2Trap::FuelExhausted,
                    pc: 5,
                    offset: 41,
                }
            })
        );
        assert_eq!(original, [20]);
        assert_eq!(arguments, [arg]);
    }
    assert_eq!(
        batch.execute_with_arguments(&[20], &[]),
        Err(Dur3BatchArgsError::SlotCount {
            expected: 2,
            state: 1,
            arguments: 0
        })
    );
    let read = build_transaction("int main(int v){return v;}").unwrap();
    let supplied =
        verify_dur3_batch(&encode_dur3_batch(&[(2, &read), (2, &read)]).unwrap()).unwrap();
    assert_eq!(
        supplied
            .execute_with_arguments(&[], &[i64::MAX])
            .unwrap()
            .result,
        Dur3BatchResult::Committed {
            value: i64::MAX,
            state: Vec::new()
        }
    );
    assert_eq!(
        supplied
            .execute_with_arguments(&[i64::MIN], &[])
            .unwrap()
            .result,
        Dur3BatchResult::Committed {
            value: i64::MIN,
            state: vec![i64::MIN]
        }
    );
}

#[test]
fn all_steps_fail_closed_before_preceding_trap_or_unselected_branch() {
    let a = build_transaction(ADD).unwrap();
    let malicious = build_transaction(TOUCH).unwrap();
    let dead = build_transaction(DEAD_TOUCH).unwrap();
    let later =
        verify_dur3_batch(&encode_dur3_batch(&[(0, &a), (10, &malicious), (10, &dead)]).unwrap())
            .unwrap();
    assert_eq!(
        later.execute_with_arguments(&[20], &[2]),
        Err(Dur3BatchArgsError::ReadOnlyWrite {
            step: 1,
            slot: 1,
            pc: 1,
            offset: 13
        })
    );
    assert!(matches!(
        later.execute_transaction(&[20, 2]).unwrap().result,
        Dur3BatchResult::RolledBack {
            step: 0,
            code: Dur2Trap::FuelExhausted,
            ..
        }
    ));
    let first =
        verify_dur3_batch(&encode_dur3_batch(&[(6, &a), (10, &dead), (10, &malicious)]).unwrap())
            .unwrap();
    assert!(matches!(
        first.execute_with_arguments(&[20], &[2]),
        Err(Dur3BatchArgsError::ReadOnlyWrite {
            step: 1,
            slot: 1,
            ..
        })
    ));
    assert_eq!(
        first.execute_transaction(&[20, 2]).unwrap().result,
        Dur3BatchResult::Committed {
            value: 22,
            state: vec![22, 2]
        }
    );
}

struct Folder(PathBuf);
impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-readonly-batch-{}-{}",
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
fn public_cli_preserves_receipts_and_inputs_and_rejects_later_argument_writes() {
    let dir = Folder::new();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .current_dir(&dir.0)
            .args(args)
            .output()
            .unwrap()
    };
    for (name, source) in [("add", ADD), ("mul", MUL), ("touch", TOUCH)] {
        let source_path = format!("{name}.dur");
        let binary_path = format!("{name}.durb");
        fs::write(dir.0.join(&source_path), source).unwrap();
        assert!(call(&["build-transaction", &source_path, &binary_path])
            .status
            .success());
    }
    for (name, first, second, program) in [
        ("ok.d3b", "6", "6", "mul.durb"),
        ("trap.d3b", "6", "5", "mul.durb"),
        ("blocked.d3b", "0", "7", "touch.durb"),
    ] {
        let built = call(&["make-dur3-batch", name, first, "add.durb", second, program]);
        assert!(built.status.success(), "{built:?}");
        assert_eq!(built.stdout, b"OK\n");
    }
    let original = encode_dur3_state(&[20]).unwrap();
    let arguments = encode_dur3_state(&[2]).unwrap();
    fs::write(dir.0.join("state.d3s"), &original).unwrap();
    fs::write(dir.0.join("args.d3s"), &arguments).unwrap();
    fs::write(dir.0.join("bad.d3s"), b"D3S1\x01\0\0\0").unwrap();
    fs::write(dir.0.join("long.d3s"), encode_dur3_state(&[2, 8]).unwrap()).unwrap();
    let cmd = "run-dur3-batch-args-v1";
    let success = call(&[cmd, "ok.d3b", "state.d3s", "args.d3s", "out"]);
    assert!(success.status.success(), "{success:?}");
    assert_eq!(success.stdout,
        b"{\"profile\":\"dur3-batch-args-v1\",\"outcome\":\"committed\",\"steps\":2,\"value\":\"44\",\"fuel_used\":12}\n");
    let expected = b"D3S1\x01\0\0\0\x2c\0\0\0\0\0\0\0";
    assert_eq!(fs::read(dir.0.join("out")).unwrap(), expected);
    for destination in ["out", "missing"] {
        let rolled = call(&[cmd, "trap.d3b", "state.d3s", "args.d3s", destination]);
        assert!(rolled.status.success(), "{rolled:?}");
        assert_eq!(rolled.stdout,
            b"{\"profile\":\"dur3-batch-args-v1\",\"outcome\":\"rolled_back\",\"step\":1,\"trap\":1,\"pc\":5,\"offset\":41,\"fuel_used\":11}\n");
    }
    let blocked = call(&[cmd, "blocked.d3b", "state.d3s", "args.d3s", "missing"]);
    assert_eq!(blocked.status.code(), Some(1), "{blocked:?}");
    assert!(blocked.stdout.is_empty());
    assert_eq!(
        String::from_utf8_lossy(&blocked.stderr).trim_end(),
        "DUR: D3B1 step 1: read-only DUR3 argument slot 1 written at instruction 1, byte 13"
    );

    for (input, output) in [
        ("bad.d3s", "missing"),
        ("long.d3s", "missing"),
        ("args.d3s", "out"),
    ] {
        let bad = call(&[cmd, "ok.d3b", "state.d3s", input, output]);
        assert_eq!(bad.status.code(), Some(1), "{bad:?}");
        assert!(bad.stdout.is_empty());
    }
    assert_eq!(fs::read(dir.0.join("out")).unwrap(), expected);
    assert_eq!(fs::read(dir.0.join("state.d3s")).unwrap(), original);
    assert_eq!(fs::read(dir.0.join("args.d3s")).unwrap(), arguments);
    assert!(!dir.0.join("missing").exists());
}
