#![forbid(unsafe_code)]

use durc::bytecode::{
    encode_dur3_batch, encode_dur3_state, verify_dur3_batch, Dur2Trap, Dur3BatchOutcome,
    Dur3BatchResult, Dur3RequestError, DUR3_MAX_BATCH_BYTES,
};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

fn program(slots: u32, op: u8, rhs: i64) -> Vec<u8> {
    let mut out = b"DUR3".to_vec();
    out.extend(slots.to_le_bytes());
    out.extend([7, 0, 0, 0, 0, 1]); // load slot 0, literal next
    out.extend(rhs.to_le_bytes());
    out.extend([op, 0, 0, 0, 0, 1, 0, 0, 0]); // combine results 0 and 1
    out.extend([8, 0, 0, 0, 0, 2, 0, 0, 0]); // write result 2 to slot 0
    out.extend([6, 2, 0, 0, 0, 0]); // return result 2, sentinel
    out
}

fn raw(steps: &[(u32, &[u8])]) -> Vec<u8> {
    let mut out = b"D3B1".to_vec();
    out.extend((steps.len() as u32).to_le_bytes());
    for (fuel, bytes) in steps {
        out.extend(fuel.to_le_bytes());
        out.extend((bytes.len() as u32).to_le_bytes());
        out.extend(*bytes);
    }
    out
}

#[test]
fn admits_canonical_wire_and_composes_in_order() {
    let a = program(2, b'+', 1);
    let b = program(2, b'*', 2);
    let steps = [(5, a.as_slice()), (5, b.as_slice())];
    let encoded = encode_dur3_batch(&steps).unwrap();
    assert_eq!(encoded, raw(&steps));
    let batch = verify_dur3_batch(&encoded).unwrap();
    assert_eq!(batch.step_count(), 2);
    assert_eq!(batch.state_slots(), 2);
    let input = [41, i64::MIN];
    assert_eq!(
        batch.execute_transaction(&input).unwrap(),
        Dur3BatchOutcome {
            fuel_used: 10,
            result: Dur3BatchResult::Committed {
                value: 84,
                state: vec![84, i64::MIN]
            },
        }
    );
    assert_eq!(input, [41, i64::MIN]);
    assert_eq!(
        batch.execute_transaction(&[41]),
        Err(Dur3RequestError::StateLength {
            expected: 2,
            actual: 1
        })
    );
}

#[test]
fn no_fuel_transfer_and_arithmetic_or_fuel_trap_discard_every_step() {
    let a = program(2, b'+', 1);
    let overflow = program(2, b'*', i64::MAX);
    let div_zero = program(2, b'/', 0);
    let last = program(2, b'+', 500);
    let input = [41, 7];
    for (fuel, source, code, pc, offset, used) in [
        (4, &a, Dur2Trap::FuelExhausted, 4, 40, 9),
        (0, &a, Dur2Trap::FuelExhausted, 0, 8, 5),
        (5, &overflow, Dur2Trap::IntegerOverflow, 2, 22, 8),
        (5, &div_zero, Dur2Trap::DivisionByZero, 2, 22, 8),
    ] {
        let wire = raw(&[(500_000, &a), (fuel, source), (1, &last)]);
        let batch = verify_dur3_batch(&wire).unwrap();
        assert_eq!(
            batch.execute_transaction(&input).unwrap(),
            Dur3BatchOutcome {
                fuel_used: used,
                result: Dur3BatchResult::RolledBack {
                    step: 1,
                    code,
                    pc,
                    offset
                },
            }
        );
        assert_eq!(input, [41, 7]);
    }
}

#[test]
fn rejects_malformed_later_programs_and_noncanonical_frames_before_execution() {
    let a = program(2, b'+', 1);
    let b = program(1, b'*', 2);
    let mut bad = a.clone();
    bad[0] = b'X';
    let header = 8;
    let first_len = 8 + a.len();
    let mut trailer = raw(&[(5, &a)]);
    trailer.push(0);
    let mut truncated = raw(&[(5, &a)]);
    truncated.pop();
    let mut oversized_program = raw(&[(5, &a)]);
    oversized_program[12..16].copy_from_slice(&100_001_u32.to_le_bytes());
    for (wire, offset) in [
        (raw(&[]), 4),
        (raw(&[(0, a.as_slice()); 17]), 4),
        (raw(&[(1_000_001, &a)]), header),
        (raw(&[(999_999, &a), (2, &a)]), header + first_len),
        (raw(&[(5, &a), (5, &bad)]), header + first_len + 8),
        (raw(&[(5, &a), (5, &b)]), header + first_len + 12),
        (trailer, header + first_len),
        (truncated, header + 8),
        (oversized_program, header + 4),
        (vec![0; DUR3_MAX_BATCH_BYTES + 1], 0),
    ] {
        assert_eq!(verify_dur3_batch(&wire).unwrap_err().offset, offset);
    }
    let full = raw(&[(62_500, a.as_slice()); 16]);
    assert_eq!(verify_dur3_batch(&full).unwrap().step_count(), 16);
    for boundary in 0..full.len() {
        assert!(verify_dur3_batch(&full[..boundary]).is_err());
    }
}

struct Folder(PathBuf);
impl Folder {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-batch-{}-{}",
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
fn public_cli_matches_wire_and_rollback_preserves_every_existing_file() {
    let folder = Folder::new();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur"))
            .current_dir(&folder.0)
            .args(args)
            .output()
            .unwrap()
    };
    let a = program(2, b'+', 1);
    let b = program(2, b'*', 2);
    let initial = encode_dur3_state(&[20, -7]).unwrap();
    fs::write(folder.0.join("a.durb"), &a).unwrap();
    fs::write(folder.0.join("b.durb"), &b).unwrap();
    fs::write(folder.0.join("bad.durb"), b"DUR2").unwrap();
    fs::write(folder.0.join("in.d3s"), &initial).unwrap();
    let created = call(&["make-dur3-batch", "ok.d3b", "5", "a.durb", "5", "b.durb"]);
    assert!(created.status.success(), "{created:?}");
    assert_eq!(created.stdout, b"OK\n");
    assert_eq!(
        fs::read(folder.0.join("ok.d3b")).unwrap(),
        raw(&[(5, &a), (5, &b)])
    );
    let run = call(&["run-dur3-batch", "ok.d3b", "in.d3s", "out.d3s"]);
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"{\"profile\":\"dur3-batch-v1\",\"outcome\":\"committed\",\"steps\":2,\"value\":\"42\",\"fuel_used\":10}\n");
    let committed = encode_dur3_state(&[42, -7]).unwrap();
    assert_eq!(fs::read(folder.0.join("out.d3s")).unwrap(), committed);

    assert!(
        call(&["make-dur3-batch", "trap.d3b", "5", "a.durb", "4", "b.durb"])
            .status
            .success()
    );
    for dest in ["missing.d3s", "out.d3s"] {
        let run = call(&["run-dur3-batch", "trap.d3b", "in.d3s", dest]);
        assert!(run.status.success(), "{run:?}");
        assert_eq!(run.stdout, b"{\"profile\":\"dur3-batch-v1\",\"outcome\":\"rolled_back\",\"step\":1,\"trap\":1,\"pc\":4,\"offset\":40,\"fuel_used\":9}\n");
    }
    let bad = call(&[
        "make-dur3-batch",
        "missing.d3b",
        "5",
        "a.durb",
        "5",
        "bad.durb",
    ]);
    assert_eq!(bad.status.code(), Some(1));
    assert!(bad.stdout.is_empty());
    let overwrite = call(&["run-dur3-batch", "ok.d3b", "in.d3s", "out.d3s"]);
    assert_eq!(overwrite.status.code(), Some(1));
    assert!(overwrite.stdout.is_empty());
    assert!(!folder.0.join("missing.d3b").exists());
    assert!(!folder.0.join("missing.d3s").exists());
    assert_eq!(fs::read(folder.0.join("in.d3s")).unwrap(), initial);
    assert_eq!(fs::read(folder.0.join("out.d3s")).unwrap(), committed);
}
