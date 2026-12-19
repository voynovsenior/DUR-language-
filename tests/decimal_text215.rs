use std::{path::Path, process::Command};

#[test]
fn cli_decimal_codec_matches_canonical_vectors() {
    // All four supported native development lanes run this same vector set.
    let cli = env!("CARGO_BIN_EXE_dur-next");
    let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/decimal-text215.dur");
    for (args, expected) in [
        (&["check-json"][..], "{\"ok\":true,\"diagnostic\":null}"),
        (&["run", "--profile", "speed"][..], "42"),
    ] {
        let out = Command::new(cli)
            .args(args)
            .arg(&source)
            .env_remove("DUR_NET_ADDR")
            .env_remove("DUR_STORAGE_ROOT")
            .output()
            .unwrap();
        assert!(out.status.success(), "{args:?}: {out:?}");
        assert!(out.stderr.is_empty(), "{args:?}: {out:?}");
        assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), expected);
    }
    let restricted = Command::new(cli)
        .arg("check-deterministic")
        .arg(&source)
        .output()
        .unwrap();
    assert_eq!(restricted.status.code(), Some(1), "{restricted:?}");
    assert!(String::from_utf8_lossy(&restricted.stderr).contains("deterministic profile"));
}
