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
fn rust_project_public_cross_unit_and_pinned_include() {
    let root = temp::reserve("typed-rust-project-import");
    let source = root.join("source");
    let out = root.join("imported");
    fs::create_dir(&source).unwrap();
    let files = [
        (
            "lib.rs",
            include_str!("../examples/genesis/import-rust-project/lib.rs"),
        ),
        (
            "alpha.rs",
            include_str!("../examples/genesis/import-rust-project/alpha.rs"),
        ),
        (
            "beta.rs",
            include_str!("../examples/genesis/import-rust-project/beta.rs"),
        ),
        (
            "rust.import",
            include_str!("../examples/genesis/import-rust-project/rust.import"),
        ),
    ];
    for (name, body) in files {
        fs::write(source.join(name), body).unwrap();
    }
    let pin = digest(files[3].1.as_bytes());
    let run = |hash: &str, dest: &std::path::Path| {
        typed_command(&[
            "project",
            "import-source",
            p(&source),
            "--from",
            "rust",
            "--manifest-sha256",
            hash,
            "--into",
            p(dest),
        ])
    };
    let report = run(&pin, &out).unwrap();
    assert!(
        report.contains("genesis-typed-rust-project-source-import-v1")
            && report.contains("\"executed\":false")
    );
    assert!(typed_command(&["project", "check", p(&out)]).is_ok());
    let lock = fs::read(out.join("dur.lock")).unwrap();
    assert!(run(&pin, &out).is_err());
    assert_eq!(lock, fs::read(out.join("dur.lock")).unwrap());
    assert!(run(&pin, &source.join("inside")).is_err());
    assert!(!source.join("inside").exists());
    fs::write(source.join("alpha.rs"), "pub fn wrong()->i64{return 3i64;}").unwrap();
    assert!(run(&pin, &root.join("never")).is_err());
    assert!(!root.join("never").exists());
    fs::remove_dir_all(root).unwrap();
}
