use std::{
    path::Path,
    process::{Command, Output},
};

fn cli(path: &Path) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("check-json")
        .arg(path)
        .output()
        .expect("run dur-next")
}

#[test]
fn cli_reports_valid_example_on_stdout() {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/main.dur");
    let out = cli(&path);
    assert_eq!(out.status.code(), Some(0), "{:?}", out);
    assert!(out.stderr.is_empty(), "{:?}", out);
    assert_eq!(out.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
}

#[test]
fn cli_reports_missing_file_as_one_machine_readable_error() {
    let name = "not-a-DUR-source-check-json-fixture.dur";
    let out = cli(&Path::new(env!("CARGO_MANIFEST_DIR")).join(name));
    assert_eq!(out.status.code(), Some(1), "{:?}", out);
    assert!(out.stderr.is_empty(), "{:?}", out);
    let doc = std::str::from_utf8(&out.stdout).expect("UTF-8 JSON");
    assert!(
        doc.starts_with(r#"{"ok":false,"diagnostic":{"severity":"error","message":""#),
        "{doc}"
    );
    assert!(doc.contains(name), "{doc}");
    assert!(doc.ends_with("\"}}\n"), "{doc}");
    assert_eq!(doc.lines().count(), 1);
}

// POSIX paths may contain these characters; Windows filenames cannot.
#[cfg(unix)]
#[test]
fn cli_escapes_arbitrary_filename_in_diagnostic_message() {
    let name = "absent\"Код\\🦀\n.dur";
    let out = cli(&Path::new(env!("CARGO_MANIFEST_DIR")).join(name));
    assert_eq!(out.status.code(), Some(1), "{:?}", out);
    assert!(out.stderr.is_empty(), "{:?}", out);
    let doc = std::str::from_utf8(&out.stdout).expect("UTF-8 JSON");
    assert!(doc.contains(r#"absent\"Код\\🦀\n.dur"#), "{doc}");
    assert_eq!(doc.lines().count(), 1);
}

struct Fixture(std::path::PathBuf);

impl Fixture {
    fn new() -> Self {
        use std::{
            env, fs, process,
            sync::atomic::{AtomicU64, Ordering},
        };
        static NONCE: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = env::temp_dir().join(format!(
                "dur-json214-{}-{}",
                process::id(),
                NONCE.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("cannot create test directory: {e}"),
            }
        }
    }

    fn put(&self, name: &str, source: &str) -> std::path::PathBuf {
        let path = self.0.join(name);
        std::fs::write(&path, source).unwrap();
        path
    }

    fn check_package(&self) -> Output {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .args(["package", "check-json"])
            .arg(&self.0)
            .output()
            .expect("run dur-next")
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn rejected(out: Output, stage: &str, code: &str, message_hint: &str) {
    assert_eq!(out.status.code(), Some(1), "{out:?}");
    assert!(out.stderr.is_empty(), "{out:?}");
    let doc = std::str::from_utf8(&out.stdout).expect("UTF-8 JSON");
    assert_eq!(doc.lines().count(), 1, "{doc}");
    assert!(
        doc.starts_with(r#"{"ok":false,"diagnostic":{"severity":"error","message":"#)
            && doc.ends_with(&format!(",\"stage\":\"{stage}\",\"code\":\"{code}\"}}}}\n")),
        "{doc}",
    );
    assert!(doc.contains(message_hint), "{doc}");
}

#[test]
fn distinguishes_source_loading_and_type_checking_failures() {
    let dir = Fixture::new();
    let main = dir.put("main.dur", "import missing; int main() { return 0; }");
    rejected(cli(&main), "load", "DUR-E-LOAD", "missing.dur");
    dir.put("missing.dur", "module missing; int helper() { return @; }");
    rejected(cli(&main), "load", "DUR-E-LOAD", "missing.dur: byte");
    dir.put("main.dur", "int main() { return true; }");
    rejected(cli(&main), "type", "DUR-E-TYPE", "return");
}

#[test]
fn package_reports_real_failing_stage_after_validating_entry() {
    let dir = Fixture::new();
    rejected(
        dir.check_package(),
        "project",
        "DUR-E-PROJECT",
        "dur.project",
    );
    dir.put(
        "dur.project",
        "name = p\nversion = invalid\nentry = main.dur\n",
    );
    rejected(dir.check_package(), "project", "DUR-E-PROJECT", "version");
    dir.put(
        "dur.project",
        "name = p\nversion = 1.0.0\nentry = main.dur\n",
    );
    rejected(dir.check_package(), "project", "DUR-E-PROJECT", "entry:");
    let main = dir.put("main.dur", "import missing; int main() { return 0; }");
    rejected(dir.check_package(), "load", "DUR-E-LOAD", "missing.dur");
    dir.put("main.dur", "int main() { return true; }");
    let single = cli(&main);
    let package = dir.check_package();
    assert_eq!(single.stdout, package.stdout);
    rejected(package, "type", "DUR-E-TYPE", "return");
    dir.put("main.dur", "int main() { return 0; }");
    let ok = dir.check_package();
    assert_eq!(ok.status.code(), Some(0), "{ok:?}");
    assert!(ok.stderr.is_empty(), "{ok:?}");
    assert_eq!(ok.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
}

#[test]
fn ownership_is_classified_after_a_well_typed_program() {
    let dir = Fixture::new();
    let main = dir.put(
        "main.dur",
        r#"
int main() {
    own Bytes owner = own_bytes(bytes_from_hex("2a"));
    own Bytes other = move owner;
    ref Bytes late = ref owner;
    return bytes_get(borrow_bytes(late), 0);
}
"#,
    );
    dir.put(
        "dur.project",
        "name = p\nversion = 1.0.0\nentry = main.dur\n",
    );
    let single = cli(&main);
    let package = dir.check_package();
    assert_eq!(single.stdout, package.stdout);
    rejected(package, "ownership", "DUR-E-OWNERSHIP", "owner");
}
