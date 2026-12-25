#![forbid(unsafe_code)]
use durc::next::genesis_project::typed_command;
use sha2::{Digest, Sha256};
use std::fs;
#[path = "support/temp_dir.rs"]
mod temp;
fn p(s: &std::path::Path) -> &str {
    s.to_str().unwrap()
}
fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
#[test]
fn c_project_header_namespace_entry_and_no_clobber() {
    let root = temp::reserve("typed-c-project-import");
    let source = root.join("source");
    let out = root.join("imported");
    fs::create_dir(&source).unwrap();
    let files = [
        (
            "lib.c",
            include_str!("../examples/genesis/import-c-project/lib.c"),
        ),
        (
            "alpha.c",
            include_str!("../examples/genesis/import-c-project/alpha.c"),
        ),
        (
            "beta.c",
            include_str!("../examples/genesis/import-c-project/beta.c"),
        ),
        (
            "durproject.h",
            include_str!("../examples/genesis/import-c-project/durproject.h"),
        ),
        (
            "c.import",
            include_str!("../examples/genesis/import-c-project/c.import"),
        ),
    ];
    for (name, body) in files {
        fs::write(source.join(name), body).unwrap();
    }
    let pin = digest(files[4].1.as_bytes());
    let run = |hash: &str, dest: &std::path::Path| {
        typed_command(&[
            "project",
            "import-source",
            p(&source),
            "--from",
            "c",
            "--manifest-sha256",
            hash,
            "--into",
            p(dest),
        ])
    };
    let report = run(&pin, &out).unwrap();
    assert!(
        report.contains("genesis-typed-c-project-source-import-v1")
            && report.contains("\"source_header_sha256\"")
    );
    assert!(typed_command(&["project", "check", p(&out)]).is_ok());
    assert!(fs::read_to_string(out.join("lib.dur"))
        .unwrap()
        .contains("int main()"));
    let lock = fs::read(out.join("dur.lock")).unwrap();
    assert!(run(&pin, &out).is_err());
    assert_eq!(lock, fs::read(out.join("dur.lock")).unwrap());
    assert!(run(&pin, &source.join("inside")).is_err());
    assert!(!source.join("inside").exists());
    let wrong = files[3].1.replace("int64_t dp_bits", "bool dp_bits");
    fs::write(source.join("durproject.h"), &wrong).unwrap();
    assert!(run(&pin, &root.join("never")).is_err());
    let manifest = files[4]
        .1
        .replace(&digest(files[3].1.as_bytes()), &digest(wrong.as_bytes()));
    fs::write(source.join("c.import"), &manifest).unwrap();
    assert!(run(&digest(manifest.as_bytes()), &root.join("never")).is_err());
    assert!(!root.join("never").exists());
    fs::remove_dir_all(root).unwrap();
}
