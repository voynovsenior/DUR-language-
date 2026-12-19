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
