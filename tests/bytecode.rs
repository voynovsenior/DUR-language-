#![forbid(unsafe_code)]

use durc::bytecode::{build, execute, verify, MAX_BYTECODE_BYTES, MAX_INSTRUCTIONS};
use std::fs;
use std::path::PathBuf;
use std::process::{Command, Output};
use std::time::{SystemTime, UNIX_EPOCH};

const SOURCE: &str = "int main(){ int x=6; return x*7; }";
const GOLDEN: &[u8] =
    b"DUR0\x01\x06\0\0\0\0\0\0\0\x02\0\0\0\0\x01\x07\0\0\0\0\0\0\0*\x01\0\0\0\x02\0\0\0\0";

#[test]
fn legacy_wire_format_and_execution_are_unchanged() {
    assert_eq!(build(SOURCE).unwrap(), GOLDEN);
    let mut bytes = GOLDEN.to_vec();
    let program = verify(&bytes).unwrap();
    assert_eq!(program.instruction_count(), 4);
    // Verified code owns its instructions and is reusable.
    bytes.fill(0xff);
    assert_eq!(program.execute().unwrap(), 42);
    assert_eq!(program.execute().unwrap(), 42);
    assert!(verify(&bytes).is_err());
    assert_eq!(execute(GOLDEN).unwrap(), 42);
    for (expr, expected) in [
        ("((17-5)*3+2)/4%6", 3),
        ("-(17 - 5)", -12),
        ("-17 / 5", -3),
        ("-17 % 5", -2),
    ] {
        let bytes = build(&format!("int main() {{ return {expr}; }}")).unwrap();
        assert_eq!(execute(&bytes).unwrap(), expected);
    }
}

#[test]
fn verification_is_not_execution() {
    let code = build("int main(){return 1/0;}").unwrap();
    assert!(verify(&code).is_ok());
    assert_eq!(execute(&code).unwrap_err().message, "arithmetic trap");

    // A corrupted suffix is reported before that valid arithmetic trap.
    let mut malformed = code;
    malformed.push(0xaa);
    assert_eq!(verify(&malformed).unwrap_err().message, "trailing bytecode");
    assert_eq!(execute(&malformed), Err(verify(&malformed).unwrap_err()));
}

fn lit(code: &mut Vec<u8>, value: i64) {
    code.push(1);
    code.extend_from_slice(&value.to_le_bytes());
}

#[test]
fn checked_arithmetic_at_i64_limits() {
    for (op, lhs, rhs) in [
        (b'+', i64::MAX, 1),
        (b'-', i64::MIN, 1),
        (b'*', i64::MAX, 2),
        (b'/', i64::MIN, -1),
        (b'%', i64::MIN, -1),
        (b'/', 7, 0),
        (b'%', 7, 0),
    ] {
        let mut code = b"DUR0".to_vec();
        lit(&mut code, lhs);
        lit(&mut code, rhs);
        code.extend_from_slice(&[op, 0, 0, 0, 0, 1, 0, 0, 0, 0]);
        assert_eq!(
            verify(&code).unwrap().execute().unwrap_err().message,
            "arithmetic trap"
        );
    }
    let mut code = b"DUR0".to_vec();
    lit(&mut code, i64::MIN);
    code.extend_from_slice(&[3, 0, 0, 0, 0, 0]);
    assert_eq!(
        verify(&code).unwrap().execute().unwrap_err().message,
        "overflow"
    );
}

#[test]
fn malformed_header_opcode_operands_and_terminator() {
    for size in 0..GOLDEN.len() {
        let prefix = &GOLDEN[..size];
        assert!(verify(prefix).is_err(), "accepted prefix of length {size}");
    }
    for (bytes, expected) in [
        (&b"DUR1\0"[..], "invalid bytecode header or size"),
        (&b"DUR0\0"[..], "empty program"),
        (&b"DUR0\xff\0"[..], "unknown opcode"),
        (&b"DUR0\x02\0\0\0\0\0"[..], "invalid register"),
        (&b"DUR0\x03\x01\0\0\0\0"[..], "invalid register"),
        (&b"DUR0\x02\xff\xff\xff\xff\0"[..], "invalid register"),
    ] {
        assert_eq!(verify(bytes).unwrap_err().message, expected);
    }
    let mut wrong_binary_rhs = GOLDEN.to_vec();
    let len = wrong_binary_rhs.len();
    wrong_binary_rhs[len - 5..len - 1].copy_from_slice(&3_u32.to_le_bytes());
    assert_eq!(
        verify(&wrong_binary_rhs).unwrap_err().message,
        "invalid register"
    );
}

#[test]
fn exact_instruction_bound() {
    let mut code = b"DUR0".to_vec();
    lit(&mut code, 42);
    for _ in 1..MAX_INSTRUCTIONS {
        code.extend_from_slice(&[2, 0, 0, 0, 0]);
    }
    code.push(0);
    let program = verify(&code).unwrap();
    assert_eq!(program.instruction_count(), MAX_INSTRUCTIONS);
    assert_eq!(program.execute().unwrap(), 42);

    code.pop();
    code.extend_from_slice(&[2, 0, 0, 0, 0, 0]);
    assert_eq!(verify(&code).unwrap_err().message, "instruction limit");

    code.resize(MAX_BYTECODE_BYTES + 1, 0);
    assert_eq!(
        verify(&code).unwrap_err().message,
        "invalid bytecode header or size"
    );
}

#[test]
fn mutate_each_wire_byte_without_panics() {
    let mut bytes = GOLDEN.to_vec();
    for index in 0..bytes.len() {
        for byte in u8::MIN..=u8::MAX {
            bytes[index] = byte;
            if let Ok(verified) = verify(&bytes) {
                let first = verified.execute();
                assert_eq!(verified.execute(), first);
            }
        }
        bytes[index] = GOLDEN[index];
    }
}

struct TempDir(PathBuf);

impl TempDir {
    fn create() -> Self {
        let now = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = std::env::temp_dir().join(format!("dur0-{}-{now}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn dur(command: &str, paths: &[&std::path::Path]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur"))
        .arg(command)
        .args(paths)
        .output()
        .unwrap()
}

#[test]
fn cli_build_verify_run_and_reject_invalid_wire() {
    let dir = TempDir::create();
    let source = dir.0.join("program.dur");
    let binary = dir.0.join("program.durb");
    fs::write(&source, SOURCE).unwrap();
    assert!(dur("build", &[&source, &binary]).status.success());
    assert_eq!(fs::read(&binary).unwrap(), GOLDEN);

    let verification = dur("verify", &[&binary]);
    assert!(verification.status.success());
    assert_eq!(verification.stdout, b"OK\n");

    let execution = dur("run", &[&binary]);
    assert!(execution.status.success());
    assert_eq!(execution.stdout, b"42\n");

    fs::write(&binary, b"DUR0\x02\0\0\0\0\0").unwrap();
    for command in ["verify", "run"] {
        let failure = dur(command, &[&binary]);
        assert!(!failure.status.success());
        assert!(failure.stdout.is_empty());
        assert!(String::from_utf8_lossy(&failure.stderr).contains("invalid register"));
    }

    fs::write(&binary, build("int main(){return 1/0;}").unwrap()).unwrap();
    assert!(dur("verify", &[&binary]).status.success());
    let failure = dur("run", &[&binary]);
    assert!(!failure.status.success());
    assert!(String::from_utf8_lossy(&failure.stderr).contains("arithmetic trap"));
}
