#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::{fs, path::Path, process::Command};

#[test]
fn utf8_scalar_and_recoverable_byte_examples_keep_distinct_native_results() {
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples");
    let work = temp_dir::reserve("dur-text-scalar-fixtures");
    let empty = work.join("no-toolchain");
    fs::create_dir(&empty).unwrap();

    let entries = [
        "text_scalars.dur",
        "unicode_escapes.dur",
        "checked_bytes.dur",
    ]
    .map(|name| root.join(name));
    for example in &entries {
        let checked = Command::new(cli)
            .arg("check-json")
            .arg(example)
            .env("PATH", &empty)
            .env_remove("DUR_NET_ADDR")
            .env_remove("DUR_STORAGE_ROOT")
            .output()
            .unwrap();
        assert!(
            checked.status.success() && checked.stderr.is_empty(),
            "{example:?}: {checked:?}"
        );
        assert_eq!(
            String::from_utf8_lossy(&checked.stdout).trim_end(),
            r#"{"ok":true,"diagnostic":null}"#
        );
    }

    // Share only the private Cargo dependencies. Each source produces its
    // own executable and the batch emits one result for each in input order.
    let built = Command::new(cli)
        .arg("run-batch")
        .args(&entries)
        .env("CARGO_NET_OFFLINE", "true")
        .env_remove("DUR_NET_ADDR")
        .env_remove("DUR_STORAGE_ROOT")
        .output()
        .unwrap();
    assert!(
        built.status.success() && built.stderr.is_empty(),
        "{built:?}"
    );
    assert_eq!(
        String::from_utf8_lossy(&built.stdout)
            .lines()
            .collect::<Vec<_>>(),
        ["42", "42", "42"]
    );
    fs::remove_dir_all(work).unwrap();
}
