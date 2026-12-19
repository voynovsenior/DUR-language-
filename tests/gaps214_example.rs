use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{self, Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = env::temp_dir().join(format!(
                "dur-gaps-example-{}-{}",
                process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("cannot create test directory: {e}"),
            }
        }
    }

    fn put(&self, name: &str, data: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(&path, data).unwrap();
        path
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli() -> Command {
    let mut cli = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    cli.env_remove("DUR_NET_ADDR")
        .env_remove("DUR_STORAGE_ROOT");
    cli
}

fn ok(out: Output, stdout: &str) {
    assert!(
        out.status.success(),
        "{}; stdout: {}; stderr: {}",
        out.status,
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), stdout);
}

fn check_rejection(entry: &Path) -> String {
    let result = cli().arg("check-json").arg(entry).output().unwrap();
    assert_eq!(result.status.code(), Some(1), "{result:?}");
    assert!(result.stderr.is_empty(), "{result:?}");
    String::from_utf8(result.stdout).unwrap()
}

#[test]
fn scoped_generic_decoder_and_returned_loan_run_as_a_package() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/gaps214");
    ok(
        cli()
            .args(["package", "check-json"])
            .arg(&root)
            .output()
            .unwrap(),
        r#"{"ok":true,"diagnostic":null}"#,
    );
    ok(
        cli().args(["package", "run"]).arg(&root).output().unwrap(),
        "42",
    );
}

#[test]
fn a_qualified_call_cannot_cross_the_private_module_boundary() {
    let fixture = Fixture::new();
    fixture.put(
        "lib/codec.dur",
        include_str!("../examples/gaps214/lib/codec.dur"),
    );
    let entry = fixture.put(
        "main.dur",
        r#"
module app scoped;
import lib.codec;
int main() {
    return lib.codec.measurement(bytes_from_hex("012a"));
}
"#,
    );
    let doc = check_rejection(&entry).to_lowercase();
    assert!(
        doc.contains("measurement")
            && (doc.contains("private")
                || doc.contains("not exported")
                || doc.contains("not public")),
        "{doc}"
    );
}

#[test]
fn local_reference_cannot_satisfy_the_callers_source_contract() {
    let fixture = Fixture::new();
    fixture.put(
        "lib/codec.dur",
        r#"
module lib.codec;
pub ref Bytes packet_view(ref Bytes source) from source {
    own Bytes local = own_bytes(bytes_from_hex("01"));
    return ref local;
}
"#,
    );
    let entry = fixture.put(
        "main.dur",
        r#"
module app scoped;
import lib.codec;
int main() {
    own Bytes frame = own_bytes(bytes_from_hex("012a"));
    ref Bytes borrowed = lib.codec.packet_view(ref frame);
    return bytes_len(borrow_bytes(borrowed));
}
"#,
    );
    let doc = check_rejection(&entry);
    assert!(
        doc.contains("DUR-E-OWNERSHIP") && doc.contains("DUR-O005"),
        "{doc}"
    );
}
