#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::{fs, path::Path, process::Command};

/// ADR 0032 instruction ordinals and offsets, independent of the runtime decoder.
const OFF: [usize; 14] = [8, 17, 26, 35, 44, 53, 58, 67, 76, 85, 94, 99, 108, 113];

fn append_args(bytes: &mut Vec<u8>, opcode: u8, operands: &[u32]) {
    bytes.push(opcode);
    for value in operands {
        bytes.extend_from_slice(&value.to_le_bytes());
    }
}

fn append_const(bytes: &mut Vec<u8>, value: i64) {
    bytes.push(1);
    bytes.extend_from_slice(&value.to_le_bytes());
}

fn program(start: i64, left: i64, right: i64, op: u8) -> Vec<u8> {
    let mut bytes = b"DUR2\x01\0\0\0".to_vec();
    append_const(&mut bytes, start);
    append_args(&mut bytes, 8, &[0, 0]); // local0 = start
    append_const(&mut bytes, 1);
    append_const(&mut bytes, left);
    append_const(&mut bytes, right);
    append_args(&mut bytes, 7, &[0]); // loop head: reload the changing counter
    append_args(&mut bytes, 4, &[5, 13]); // zero trips: no arithmetic
    append_args(&mut bytes, b'+', &[5, 2]);
    append_args(&mut bytes, 8, &[0, 7]);
    append_args(&mut bytes, 4, &[7, 11]); // last iteration only
    append_args(&mut bytes, 5, &[5]);
    append_args(&mut bytes, op, &[3, 4]);
    append_args(&mut bytes, 6, &[11]);
    append_args(&mut bytes, 6, &[5]);
    bytes.push(0);
    bytes
}

#[derive(Clone, Copy)]
enum End {
    Value(i64),
    Trap(u8),
}

fn observe(file: &Path, trips: usize, op: u8, left: i64, right: i64, end: End) {
    fs::write(file, program(-(trips as i64), left, right, op)).unwrap();
    // Independently enumerate the expected dynamic basic-block path; don't use the
    // implementation's verifier, decoder, interpreter, lowering, or receipt producer.
    let mut trace = vec![0, 1, 2, 3, 4];
    if trips == 0 {
        trace.extend([5, 6, 13]);
    } else {
        for _ in 1..trips {
            trace.extend([5, 6, 7, 8, 9, 10]);
        }
        trace.extend([5, 6, 7, 8, 9, 11]);
        if let End::Value(_) = end {
            trace.push(12);
        }
    }
    for fuel in 0..=trace.len() + 1 {
        let trapped = |code: u8, pc: usize, used: usize| {
            format!("{{\"profile\":\"dur2-integer-v1\",\"outcome\":\"trapped\",\"trap\":{code},\"pc\":{pc},\"offset\":{},\"fuel_used\":{used}}}\n", OFF[pc])
        };
        let expected = if let Some(&next) = trace.get(fuel) {
            trapped(1, next, fuel)
        } else {
            match end {
                End::Value(value) => format!("{{\"profile\":\"dur2-integer-v1\",\"outcome\":\"returned\",\"value\":{value},\"fuel_used\":{}}}\n", trace.len()),
                End::Trap(code) => trapped(code, 11, trace.len()),
            }
        };
        let out = Command::new(env!("CARGO_BIN_EXE_dur"))
            .arg("run-dur2-v1").arg(file).arg("--fuel").arg(fuel.to_string()).output().unwrap();
        assert!(out.status.success(), "{out:?}");
        assert!(out.stderr.is_empty(), "{out:?}");
        // Windows stdout may use native line termination. The record itself is exact.
        assert_eq!(String::from_utf8(out.stdout).unwrap().replace("\r\n", "\n"), expected,
                   "trips={trips}, op={}, lhs={left}, rhs={right}, fuel={fuel}", char::from(op));
    }
}

#[test]
fn negative_loop_truth_and_late_arithmetic_match_every_fuel_prefix() {
    let dir = temp_dir::reserve("dur2-loop-fuel-edges");
    let file = dir.join("program.durb");
    // Early exit skips both traps. At later iterations fuel wins only when the
    // arithmetic instruction itself has not yet been charged. Signed division
    // truncates toward zero and remainder keeps the sign of the dividend.
    for (n, op, a, b, result) in [
        (0, b'/', 7, 0, End::Value(0)),
        (0, b'%', i64::MIN, -1, End::Value(0)),
        (1, b'/', -7, 3, End::Value(-2)),
        (3, b'%', -7, 3, End::Value(-1)),
        (3, b'/', 7, -3, End::Value(-2)),
        (3, b'%', 7, -3, End::Value(1)),
        (3, b'/', i64::MIN, -1, End::Trap(2)),
        (3, b'%', i64::MIN, -1, End::Trap(2)),
        (3, b'/', 7, 0, End::Trap(3)),
        (3, b'%', 7, 0, End::Trap(3)),
    ] {
        observe(&file, n, op, a, b, result);
    }
    fs::remove_dir_all(dir).unwrap();
}
