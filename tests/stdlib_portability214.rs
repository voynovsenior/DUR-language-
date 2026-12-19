use std::{path::Path, process::Command};

#[test]
fn native_codec_unicode_and_json_vectors() {
    // This test runs on every supported native CI runner; one local success is not a matrix.
    let compiler = env!("CARGO_BIN_EXE_dur-next");
    let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/stdlib-portability214.dur");
    for (command, expected) in [
        ("check-json", r#"{"ok":true,"diagnostic":null}"#),
        ("run", "42"),
    ] {
        let out = Command::new(compiler)
            .arg(command)
            .arg(&source)
            .env_remove("DUR_NET_ADDR")
            .env_remove("DUR_STORAGE_ROOT")
            .output()
            .unwrap();
        assert!(out.status.success(), "{command}: {out:?}");
        assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), expected);
    }
}
