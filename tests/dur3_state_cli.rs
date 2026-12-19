#![forbid(unsafe_code)]

use std::{
    env, fs,
    path::PathBuf,
    process::{self, Command},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);
const DUR: &str = env!("CARGO_BIN_EXE_dur");

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        loop {
            let path = env::temp_dir().join(format!(
                "dur3-state-cli-{}-{}",
                process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => {}
                Err(err) => panic!("test directory: {err}"),
            }
        }
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn public_state_commands_preserve_extreme_i64_slots_and_never_overwrite() {
    let dir = Fixture::new();
    let snapshot = dir.0.join("state.d3s");
    let made = Command::new(DUR)
        .arg("make-dur3-state")
        .arg(&snapshot)
        .args(["-9223372036854775808", "0", "9223372036854775807"])
        .output()
        .unwrap();
    assert!(made.status.success(), "{made:?}");
    assert_eq!(String::from_utf8_lossy(&made.stdout).trim_end(), "OK");
    let mut expected = b"D3S1".to_vec();
    expected.extend_from_slice(&3_u32.to_le_bytes());
    for x in [i64::MIN, 0, i64::MAX] {
        expected.extend_from_slice(&x.to_le_bytes());
    }
    assert_eq!(fs::read(&snapshot).unwrap(), expected);
    let read = Command::new(DUR)
        .arg("inspect-dur3-state")
        .arg(&snapshot)
        .output()
        .unwrap();
    assert!(read.status.success(), "{read:?}");
    assert_eq!(
        String::from_utf8_lossy(&read.stdout).trim_end(),
        r#"{"profile":"dur3-transaction-v1","slots":["-9223372036854775808","0","9223372036854775807"]}"#
    );

    let replaces = Command::new(DUR)
        .arg("make-dur3-state")
        .arg(&snapshot)
        .arg("42")
        .output()
        .unwrap();
    assert_eq!(replaces.status.code(), Some(1));
    assert!(replaces.stdout.is_empty(), "{replaces:?}");
    assert_eq!(fs::read(&snapshot).unwrap(), expected);
}

#[test]
fn invalid_text_and_noncanonical_wire_do_not_publish_or_print_a_state() {
    let dir = Fixture::new();
    let target = dir.0.join("must-not-exist.d3s");
    for invalid in [
        "+1",
        "00",
        "-0",
        " 1",
        "1.0",
        "9223372036854775808",
        "−1",
        "",
    ] {
        let made = Command::new(DUR)
            .arg("make-dur3-state")
            .arg(&target)
            .arg(invalid)
            .output()
            .unwrap();
        assert_eq!(made.status.code(), Some(1), "{invalid:?}: {made:?}");
        assert!(made.stdout.is_empty());
        assert!(!target.exists());
    }
    let too_many = Command::new(DUR)
        .arg("make-dur3-state")
        .arg(&target)
        .args(std::iter::repeat_n("0", 257))
        .output()
        .unwrap();
    assert_eq!(too_many.status.code(), Some(1));
    assert!(!target.exists());

    fs::write(&target, b"D3S1\0\0\0\0\0").unwrap();
    let parsed = Command::new(DUR)
        .arg("inspect-dur3-state")
        .arg(&target)
        .output()
        .unwrap();
    assert_eq!(parsed.status.code(), Some(1));
    assert!(parsed.stdout.is_empty(), "{parsed:?}");
    assert_eq!(fs::read(target).unwrap(), b"D3S1\0\0\0\0\0");
}

#[test]
fn text_snapshot_validation_boundaries_and_errors() {
    use durc::bytecode::{
        decode_dur3_state_text as decode, encode_dur3_state_text as encode,
        DUR3_MAX_STATE_TEXT_BYTES,
    };

    let golden = b"D3T1\n3\n-9223372036854775808\n0\n9223372036854775807\n";
    assert_eq!(decode(golden).unwrap(), [i64::MIN, 0, i64::MAX]);
    assert_eq!(encode(&[i64::MIN, 0, i64::MAX]).unwrap(), golden);
    assert_eq!(decode(b"D3T1\n0\n").unwrap(), []);
    assert_eq!(encode(&[]).unwrap(), b"D3T1\n0\n");
    let max = vec![i64::MIN; 256];
    let encoded = encode(&max).unwrap();
    assert_eq!(DUR3_MAX_STATE_TEXT_BYTES, 5385);
    assert_eq!(encoded.len(), DUR3_MAX_STATE_TEXT_BYTES);
    assert_eq!(decode(&encoded).unwrap(), max);
    assert!(encode(&[0; 257]).is_err());
    let oversize = vec![0; DUR3_MAX_STATE_TEXT_BYTES + 1];
    assert_eq!(decode(&oversize).unwrap_err().offset, 0);

    for (wire, offset) in [
        (&b"\xEF\xBB\xBFD3T1\n0\n"[..], 0),
        (b"D3T2\n0\n", 0),
        (b"D3T1\r\n0\r\n", 0),
        (b"D3T1\n", 5),
        (b"D3T1\n\n", 5),
        (b"D3T1\n00\n", 5),
        (b"D3T1\n257\n", 5),
        (b"D3T1\n+1\n", 5),
        (b"D3T1\n-1\n", 5),
        (b"D3T1\n1\n", 7),
        (b"D3T1\n1\n0", 7),
        (b"D3T1\n1\n\n", 7),
        (b"D3T1\n1\n 1\n", 7),
        (b"D3T1\n1\n-0\n", 7),
        (b"D3T1\n1\n-00\n", 7),
        (b"D3T1\n1\n+1\n", 7),
        (b"D3T1\n1\n1.0\n", 7),
        (b"D3T1\n1\n\xff\n", 7),
        (b"D3T1\n1\n9223372036854775808\n", 7),
        (b"D3T1\n1\n-9223372036854775809\n", 7),
        (b"D3T1\n1\n0\n0\n", 9),
        (b"D3T1\n0\n\n", 7),
    ] {
        assert_eq!(decode(wire).unwrap_err().offset, offset, "{wire:?}");
    }
}

#[test]
fn text_interchange_cli_preserves_exact_wire_and_replay() {
    let dir = Fixture::new();
    let text = dir.0.join("original.d3t");
    let binary = dir.0.join("imported.d3s");
    let text_again = dir.0.join("exported.d3t");
    let source = dir.0.join("transaction.dur");
    let program = dir.0.join("transaction.durb");
    let original = b"D3T1\n2\n40\n2\n";
    let success = |op, paths: &[&std::path::Path]| {
        let out = Command::new(DUR).arg(op).args(paths).output().unwrap();
        assert!(out.status.success(), "{op}: {out:?}");
        assert!(out.stderr.is_empty(), "{op}: {out:?}");
        out.stdout
    };
    fs::write(&text, original).unwrap();
    assert_eq!(
        success("import-dur3-state-text", &[&text, &binary]),
        b"OK\n"
    );
    assert_eq!(
        fs::read(&binary).unwrap(),
        b"D3S1\x02\0\0\0\x28\0\0\0\0\0\0\0\x02\0\0\0\0\0\0\0"
    );
    assert_eq!(
        success("export-dur3-state-text", &[&binary, &text_again]),
        b"OK\n"
    );
    assert_eq!(fs::read(&text_again).unwrap(), original);
    fs::write(
        &source,
        "int main(mut int balance, int delta) { balance = balance + delta; return balance; }",
    )
    .unwrap();
    assert!(success("build-transaction", &[&source, &program]).is_empty());
    let committed = dir.0.join("committed.d3s");
    let receipt = success("run-dur3-v1", &[&program, &binary, &committed]);
    assert!(String::from_utf8_lossy(&receipt).contains(r#""value":42"#));
    let as_text = dir.0.join("committed.d3t");
    success("export-dur3-state-text", &[&committed, &as_text]);
    assert_eq!(fs::read(as_text).unwrap(), b"D3T1\n2\n42\n2\n");
    assert_eq!(fs::read(&text).unwrap(), original);
    assert_eq!(fs::read(&binary).unwrap()[8], 40);

    let invalid = dir.0.join("invalid.d3t");
    let never = dir.0.join("no-output");
    fs::write(&invalid, b"D3T1\n1\n-0\n").unwrap();
    for (op, input, output) in [
        ("import-dur3-state-text", &invalid, &never),
        ("import-dur3-state-text", &text, &binary),
        ("export-dur3-state-text", &invalid, &never),
        ("export-dur3-state-text", &binary, &text_again),
    ] {
        let out = Command::new(DUR)
            .arg(op)
            .arg(input)
            .arg(output)
            .output()
            .unwrap();
        assert_eq!(out.status.code(), Some(1), "{op}: {out:?}");
        assert!(out.stdout.is_empty(), "{op}: {out:?}");
    }
    assert!(!never.exists());
    assert_eq!(fs::read(text_again).unwrap(), original);
}
