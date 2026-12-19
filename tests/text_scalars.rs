use std::{path::Path, process::Command};

#[test]
fn utf8_scalar_slicing_and_indexing_through_native_cli() {
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/text_scalars.dur");
    let check = Command::new(cli)
        .arg("check-json")
        .arg(&example)
        .output()
        .unwrap();
    assert!(check.status.success(), "{check:?}");
    assert_eq!(check.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
    let run = Command::new(cli)
        .arg("run")
        .arg(&example)
        .env_remove("DUR_NET_ADDR")
        .env_remove("DUR_STORAGE_ROOT")
        .output()
        .unwrap();
    assert!(run.status.success(), "{run:?}");
    assert_eq!(String::from_utf8_lossy(&run.stdout).trim(), "42");
}

#[test]
fn unicode_escapes_use_exact_scalars_in_native_source() {
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/unicode_escapes.dur");
    for (op, expected) in [
        ("check-json", "{\"ok\":true,\"diagnostic\":null}"),
        ("run", "42"),
    ] {
        let out = Command::new(cli)
            .arg(op)
            .arg(&example)
            .env_remove("DUR_NET_ADDR")
            .env_remove("DUR_STORAGE_ROOT")
            .output()
            .unwrap();
        assert!(out.status.success(), "{out:?}");
        assert_eq!(String::from_utf8_lossy(&out.stdout).trim_end(), expected);
    }
}

#[test]
fn recoverable_byte_index_and_slice_run_with_fallbacks() {
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/checked_bytes.dur");
    let accepted = Command::new(cli)
        .arg("check-json")
        .arg(&example)
        .env("PATH", example.with_extension("no-toolchain"))
        .output()
        .unwrap();
    assert!(accepted.status.success(), "{accepted:?}");
    let out = Command::new(cli).arg("run").arg(example).output().unwrap();
    assert!(out.status.success(), "{out:?}");
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim_end(), "42");
}
