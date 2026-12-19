use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{self, Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const EXAMPLE: &str = include_str!("../examples/ownership141.dur");
static NEXT: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-ownership141-{}-{}-{}",
            process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos(),
            NEXT.fetch_add(1, Ordering::Relaxed),
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn source(&self, source: &str) -> PathBuf {
        let path = self.0.join("ownership fixture.dur");
        fs::write(&path, source).unwrap();
        path
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli() -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    command
        .env_remove("DUR_NET_ADDR")
        .env_remove("DUR_STORAGE_ROOT");
    command
}

fn ok(out: Output, stdout: &str) {
    assert!(
        out.status.success(),
        "{}; stderr: {}",
        out.status,
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), stdout);
}

fn check_error(path: &Path) -> String {
    let out = cli().arg("check").arg(path).output().unwrap();
    assert!(!out.status.success(), "accepted {}", path.display());
    let text = String::from_utf8(out.stderr).unwrap().to_lowercase();
    assert!(!text.is_empty() && !text.contains("panicked"), "{text}");
    text
}

#[test]
fn native_reborrow_replace_and_move_after_each_last_use() {
    let fixture = Fixture::new();
    let src = fixture.source(EXAMPLE);
    let exe = fixture
        .0
        .join(format!("ownership demo{}", env::consts::EXE_SUFFIX));
    ok(cli().arg("build").arg(&src).arg(&exe).output().unwrap(), "");
    ok(
        Command::new(exe)
            .env_remove("DUR_NET_ADDR")
            .env_remove("DUR_STORAGE_ROOT")
            .output()
            .unwrap(),
        "142",
    );
}

#[test]
fn checker_rejects_move_then_borrow_and_overlapping_live_loans() {
    let fixture = Fixture::new();
    let src = fixture.source(
        r#"
int moved() {
    own Bytes owner = own_bytes(bytes_from_hex("2a"));
    own Bytes destination = move owner;
    ref Bytes old = ref owner;
    return bytes_get(borrow_bytes(old), 0);
}
int overlapping() {
    mut own Bytes owner = own_bytes(bytes_from_hex("2a"));
    ref Bytes live = ref owner;
    mut ref Bytes writer = mut ref owner;
    int replaced = replace_bytes(writer, bytes_from_hex("64"));
    // The shared reference must still be live when the exclusive loan starts.
    return bytes_get(borrow_bytes(live), 0);
}
int main() { return moved() + overlapping(); }
"#,
    );
    let error = check_error(&src);
    assert!(
        error.contains("e0382") || error.contains("moved value") || error.contains("after move"),
        "{error}"
    );
    assert!(
        error.contains("e0502") || (error.contains("mutable") && error.contains("borrow")),
        "{error}"
    );
}

#[test]
fn marker_bounds_require_an_explicit_unique_implementation() {
    let fixture = Fixture::new();
    let supported = fixture.source(
        "trait Visible {} impl Visible for int {}
         T id<T: Visible>(T value) { return value; }
         int main() { return id(17); }",
    );
    ok(
        cli().arg("check-json").arg(&supported).output().unwrap(),
        r#"{"ok":true,"diagnostic":null}"#,
    );

    let missing = fixture.source(
        "trait Visible {} impl Visible for int {}
         T id<T: Visible>(T value) { return value; }
         int main() { if (id(true)) { return 1; } return 0; }",
    );
    let error = check_error(&missing);
    assert!(
        error.contains("visible")
            && (error.contains("bound") || error.contains("trait") || error.contains("implement")),
        "{error}"
    );

    let duplicate = fixture.source(
        "trait Visible {} impl Visible for int {} impl Visible for int {}
         int main() { return 0; }",
    );
    let error = check_error(&duplicate);
    assert!(
        error.contains("duplicat") || error.contains("conflict") || error.contains("already"),
        "{error}"
    );
}
