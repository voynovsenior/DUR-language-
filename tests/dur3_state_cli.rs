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
