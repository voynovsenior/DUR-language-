// End-to-end language semantics, not just direct calls to the Rust host library.
// Compile one native program and select its independent trap cases via a single
// byte in an isolated storage directory. No network capability is used.
use std::{
    env, fs,
    path::PathBuf,
    process::{self, Command},
    sync::atomic::{AtomicU64, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let suffix = NEXT.fetch_add(1, Ordering::Relaxed);
            let path = env::temp_dir().join(format!(
                "dur-conformance13-{}-{nonce}-{suffix}",
                process::id()
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(e) => panic!("cannot create conformance fixture: {e}"),
            }
        }
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const SOURCE: &str = r#"
int main() {
    int mode = bytes_get(store_read("mode"), 0);
    if (mode == 1) { return float_to_int(1.0 / -0.0); }
    if (mode == 2) { return float_to_int(1.0 % -0.0); }
    if (mode == 3) { return float_to_int(1.0e308 * 2.0); }
    if (mode == 4) {
        mut float64[1] a = [1.0e308]; a[0] += a[0];
        return float_to_int(a[0]);
    }
    if (mode == 5) { return 9223372036854775807 + 1; }
    if (mode == 6) { return vec_get(vec_push(vec_new(), 5), -1); }
    if (mode == 7) { return vec_len(vec_set(vec_push(vec_new(), 5), 1, 0)); }
    if (mode == 8) { return i64_from_be(bytes_from_hex("00000000000000")); }
    if (mode == 9) { return i64_from_be(bytes_from_hex("000000000000000000")); }
    if (mode == 10) { return float_to_int(int_to_float(9223372036854775807)); }

    if (float_to_int(7.875) != 7 || float_to_int(-7.875) != -7) { return 1; }
    if (float_to_int(-0.0) != 0) { return 2; }
    if (int_to_float(9007199254740993) != 9007199254740992.0) { return 3; }
    if (int_to_float(9007199254740995) != 9007199254740996.0) { return 4; }
    int low = -9223372036854775807 - 1;
    if (float_to_int(int_to_float(low)) != low) { return 5; }
    mut float64[2] a = [1.25, -2.5];
    a[0] += 0.75;
    a[1] *= a[0];
    if (a[0] != 2.0 || a[1] != -5.0 || -7.5 % 2.0 != -1.5) { return 6; }
    if (-7 / 3 != -2 || -7 % 3 != -1 || 7 / -3 != -2) { return 7; }

    IntVec empty = vec_new();
    IntVec first = vec_push(empty, -17);
    IntVec second = vec_push(first, 22);
    IntVec edited = vec_set(second, 0, 3);
    if (vec_len(empty) != 0 || vec_len(first) != 1 || vec_len(edited) != 2) { return 8; }
    if (vec_get(first, 0) != -17 || vec_get(second, 0) != -17) { return 9; }
    if (vec_get(edited, 0) != 3 || vec_get(edited, 1) != 22) { return 10; }
    if (!text_eq(bytes_to_hex(i64_to_be(-2)), "fffffffffffffffe")) { return 11; }
    if (!text_eq(bytes_to_hex(i64_to_be(72623859790382856)), "0102030405060708")) { return 12; }
    if (i64_from_be(bytes_from_hex("8000000000000000")) != low) { return 13; }
    if (i64_from_be(bytes_from_hex("7fffffffffffffff")) != 9223372036854775807) { return 14; }
    return 130;
}
"#;

#[test]
fn native_numeric_collection_wire_conformance() {
    let dir = Fixture::new();
    let source = dir.0.join("math.dur");
    let exe = dir.0.join(format!("checks{}", env::consts::EXE_SUFFIX));
    fs::write(&source, SOURCE).unwrap();
    let build = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("build")
        .arg(&source)
        .arg(&exe)
        .output()
        .unwrap();
    assert!(
        build.status.success(),
        "native build: {}",
        String::from_utf8_lossy(&build.stderr)
    );

    let run = |mode: u8| {
        fs::write(dir.0.join("mode"), [mode]).unwrap();
        Command::new(&exe)
            .env("DUR_STORAGE_ROOT", &dir.0)
            .env_remove("DUR_NET_ADDR")
            .output()
            .unwrap()
    };
    let valid = run(0);
    assert!(
        valid.status.success(),
        "{}",
        String::from_utf8_lossy(&valid.stderr)
    );
    assert_eq!(
        String::from_utf8_lossy(&valid.stdout).trim(),
        "130",
        "success probe failed"
    );
    for (mode, reason) in [
        (1, "division by zero"),
        (2, "remainder by zero"),
        (3, "multiplication overflow"),
        (4, "addition overflow"),
        (5, "addition overflow"),
        (6, "index out of bounds"),
        (7, "index out of bounds"),
        (8, "exactly 8 bytes"),
        (9, "exactly 8 bytes"),
        (10, "i64 range"),
    ] {
        let out = run(mode);
        assert!(!out.status.success(), "mode {mode} did not halt");
        let text = String::from_utf8_lossy(&out.stderr);
        assert!(text.contains(reason), "mode {mode}: {text}");
    }
}

#[test]
fn strict_float_types_rejected_at_check_time() {
    let dir = Fixture::new();
    let source = dir.0.join("bad.dur");
    for body in [
        "float64 x = 1.0 + 1; return 0;",
        "int n = 1.0; return n;",
        "float64[2] a = [1.0, 2]; return 0;",
        "mut float64[1] a = [1.0]; a[0] *= 2; return 0;",
        "if (1.0 == 1) { return 1; } return 0;",
    ] {
        fs::write(&source, format!("int main() {{ {body} }}")).unwrap();
        let out = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("check")
            .arg(&source)
            .output()
            .unwrap();
        assert!(!out.status.success(), "accepted {body}");
        let stderr = String::from_utf8_lossy(&out.stderr);
        assert!(
            !stderr.contains("panicked") && !stderr.is_empty(),
            "{body}: {stderr}"
        );
    }
}
