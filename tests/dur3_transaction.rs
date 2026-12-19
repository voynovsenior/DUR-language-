use durc::bytecode::{
    self, decode_dur3_state, encode_dur3_state, verify_dur3, Dur2Trap, Dur3Outcome,
    Dur3RequestError, Dur3Result, DUR3_MAX_FUEL, DUR3_MAX_STATE_BYTES, DUR3_MAX_STATE_SLOTS,
};
use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{self, Command, Output},
    time::{SystemTime, UNIX_EPOCH},
};

fn literal(n: i64) -> Vec<u8> {
    let mut op = vec![1];
    op.extend_from_slice(&n.to_le_bytes());
    op
}
fn indices(op: u8, values: &[u32]) -> Vec<u8> {
    let mut bytes = vec![op];
    for value in values {
        bytes.extend_from_slice(&value.to_le_bytes());
    }
    bytes
}
fn wire(slots: u32, instructions: &[Vec<u8>]) -> Vec<u8> {
    let mut bytes = b"DUR3".to_vec();
    bytes.extend_from_slice(&slots.to_le_bytes());
    for inst in instructions {
        bytes.extend_from_slice(inst);
    }
    bytes.push(0);
    bytes
}
fn prefix() -> Vec<Vec<u8>> {
    vec![
        indices(7, &[0]),
        literal(1),
        indices(b'+', &[0, 1]),
        indices(8, &[0, 2]),
    ]
}
fn increment() -> Vec<u8> {
    let mut instructions = prefix();
    instructions.push(indices(6, &[2]));
    wire(2, &instructions)
}
fn late_trap(op: u8, lhs: i64, rhs: i64) -> Vec<u8> {
    let mut instructions = prefix();
    instructions.extend([
        literal(lhs),
        literal(rhs),
        indices(op, &[4, 5]),
        indices(6, &[6]),
    ]);
    wire(2, &instructions)
}

#[test]
fn initialized_slots_are_explicit_and_profile_admission_is_separate() {
    let code = increment();
    let txn = verify_dur3(&code).unwrap();
    assert_eq!(txn.instruction_count(), 5);
    assert_eq!(txn.state_slots(), 2);
    assert!(bytecode::verify(&code).is_err());
    assert!(bytecode::verify_dur2(&code).is_err());
    let mut dur2 = code.clone();
    dur2[..4].copy_from_slice(b"DUR2");
    assert!(verify_dur3(&dur2).is_err());
    assert_eq!(
        bytecode::verify_dur2(&dur2).unwrap_err().message,
        "local not initialized on all paths"
    );

    let input = [41, 7];
    let expected = Dur3Outcome {
        fuel_used: 5,
        result: Dur3Result::Committed {
            value: 42,
            state: vec![42, 7],
        },
    };
    assert_eq!(txn.execute_transaction(&input, 5), Ok(expected.clone()));
    assert_eq!(txn.execute_transaction(&input, DUR3_MAX_FUEL), Ok(expected));
    assert_eq!(input, [41, 7]);
    assert_eq!(
        txn.execute_transaction(&[41], 5),
        Err(Dur3RequestError::StateLength {
            expected: 2,
            actual: 1
        }),
    );
    assert_eq!(
        txn.execute_transaction(&input, DUR3_MAX_FUEL + 1),
        Err(Dur3RequestError::FuelLimit)
    );
}

#[test]
fn after_staged_writes_fuel_and_arithmetic_traps_discard_the_snapshot() {
    let input = [41, 7];
    let inc = verify_dur3(&increment()).unwrap();
    assert_eq!(
        inc.execute_transaction(&input, 4),
        Ok(Dur3Outcome {
            fuel_used: 4,
            result: Dur3Result::RolledBack {
                code: Dur2Trap::FuelExhausted,
                pc: 4,
                offset: 40
            },
        })
    );
    for (op, lhs, rhs, code) in [
        (b'/', 7, 0, Dur2Trap::DivisionByZero),
        (b'%', -7, 0, Dur2Trap::DivisionByZero),
        (b'+', i64::MAX, 1, Dur2Trap::IntegerOverflow),
    ] {
        let txn = verify_dur3(&late_trap(op, lhs, rhs)).unwrap();
        assert_eq!(
            txn.execute_transaction(&input, 7),
            Ok(Dur3Outcome {
                fuel_used: 7,
                result: Dur3Result::RolledBack {
                    code,
                    pc: 6,
                    offset: 58
                },
            })
        );
        assert_eq!(input, [41, 7]);
    }
    assert_eq!(
        inc.execute_transaction(&input, 5).unwrap().result,
        Dur3Result::Committed {
            value: 42,
            state: vec![42, 7]
        }
    );
}

#[test]
fn seeded_state_survives_backedges_and_is_committed_only_on_return() {
    let code = wire(
        2,
        &[
            indices(7, &[0]),
            indices(4, &[0, 10]),
            indices(7, &[1]),
            literal(2),
            indices(b'+', &[2, 3]),
            indices(8, &[1, 4]),
            literal(1),
            indices(b'-', &[0, 6]),
            indices(8, &[0, 7]),
            indices(5, &[0]),
            indices(7, &[1]),
            indices(6, &[10]),
        ],
    );
    let txn = verify_dur3(&code).unwrap();
    assert_eq!(
        txn.execute_transaction(&[21, 0], 214),
        Ok(Dur3Outcome {
            fuel_used: 214,
            result: Dur3Result::Committed {
                value: 42,
                state: vec![0, 42]
            },
        })
    );
    let outcome = txn.execute_transaction(&[21, 0], 213).unwrap();
    assert_eq!(outcome.fuel_used, 213);
    assert_eq!(
        outcome.result,
        Dur3Result::RolledBack {
            code: Dur2Trap::FuelExhausted,
            pc: 11,
            offset: code.len() as u32 - 6,
        }
    );
}

#[test]
fn snapshot_codec_is_canonical_bounded_and_exact() {
    assert_eq!(encode_dur3_state(&[]).unwrap(), b"D3S1\0\0\0\0");
    let values = [i64::MIN, 0, -7, i64::MAX];
    let encoded = encode_dur3_state(&values).unwrap();
    let mut expected = b"D3S1\x04\x00\x00\x00".to_vec();
    for value in values {
        expected.extend_from_slice(&value.to_le_bytes());
    }
    assert_eq!(encoded, expected);
    assert_eq!(decode_dur3_state(&encoded).unwrap(), values);
    let mut trailing = encoded.clone();
    trailing.push(0);
    assert!(decode_dur3_state(&trailing).is_err());
    assert!(decode_dur3_state(&encoded[..encoded.len() - 1]).is_err());
    let too_many = vec![0; DUR3_MAX_STATE_SLOTS + 1];
    assert!(encode_dur3_state(&too_many).is_err());
    let maximum = vec![i64::MAX; DUR3_MAX_STATE_SLOTS];
    let bytes = encode_dur3_state(&maximum).unwrap();
    assert_eq!(bytes.len(), DUR3_MAX_STATE_BYTES);
    assert_eq!(decode_dur3_state(&bytes).unwrap(), maximum);
}

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = env::temp_dir().join(format!("dur3-state-{}-{nanos}", process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn run(program: &Path, state: &Path, output: &Path, fuel: &str) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur"))
        .arg("run-dur3-v1")
        .arg(program)
        .arg(state)
        .arg(output)
        .args(["--fuel", fuel])
        .output()
        .unwrap()
}

#[test]
fn cli_commits_new_snapshot_after_return_and_never_touches_existing_files() {
    let dir = Temp::new();
    let program = dir.0.join("program.durb");
    let input = dir.0.join("input.d3s");
    let output = dir.0.join("output.d3s");
    let original = encode_dur3_state(&[41, 7]).unwrap();

    fs::write(&program, increment()).unwrap();
    fs::write(&input, &original).unwrap();
    let out = run(&program, &input, &output, "4");
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"rolled_back\",\"trap\":1,\"pc\":4,\"offset\":40,\"fuel_used\":4}\n");
    assert!(!output.exists());
    assert_eq!(fs::read(&input).unwrap(), original);

    let out = run(&program, &input, &output, "5");
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"committed\",\"value\":42,\"fuel_used\":5}\n");
    let committed = encode_dur3_state(&[42, 7]).unwrap();
    assert_eq!(fs::read(&output).unwrap(), committed);

    let out = run(&program, &input, &output, "5");
    assert!(!out.status.success() && out.stdout.is_empty(), "{out:?}");
    assert_eq!(fs::read(&output).unwrap(), committed);
    let out = run(&program, &input, &input, "5");
    assert!(!out.status.success() && out.stdout.is_empty(), "{out:?}");
    assert_eq!(fs::read(&input).unwrap(), original);

    fs::write(&program, late_trap(b'/', 7, 0)).unwrap();
    let out = run(&program, &input, &output, "7");
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"{\"profile\":\"dur3-transaction-v1\",\"outcome\":\"rolled_back\",\"trap\":3,\"pc\":6,\"offset\":58,\"fuel_used\":7}\n");
    assert_eq!(fs::read(&output).unwrap(), committed);
    assert_eq!(fs::read(&input).unwrap(), original);
    assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 3);
}
