use std::{path::Path, process::Command};

#[test]
fn propagation_preserves_prior_constructor_effects_and_loop_match_control() {
    let compiler = env!("CARGO_BIN_EXE_dur-next");
    let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/algebraic-evaluation214.dur");
    let check = Command::new(compiler)
        .arg("check-json")
        .arg(&source)
        .env("PATH", "")
        .output()
        .unwrap();
    assert!(check.status.success(), "{check:?}");
    assert_eq!(check.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
    let run = Command::new(compiler)
        .arg("run")
        .arg(&source)
        .output()
        .unwrap();
    assert!(run.status.success(), "{run:?}");
    assert_eq!(String::from_utf8_lossy(&run.stdout).trim(), "42");
}
