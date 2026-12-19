use std::{path::Path, process::Command};

#[test]
fn scoped_measurement_package_runs_option_and_result_propagation() {
    let compiler = env!("CARGO_BIN_EXE_dur-next");
    let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/propagation214");
    let check = Command::new(compiler)
        .args(["package", "check-json"])
        .arg(&example)
        .output()
        .unwrap();
    assert!(check.status.success(), "{check:?}");
    assert_eq!(check.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
    let run = Command::new(compiler)
        .args(["package", "run"])
        .arg(&example)
        .env_remove("DUR_NET_ADDR")
        .env_remove("DUR_STORAGE_ROOT")
        .output()
        .unwrap();
    assert!(run.status.success(), "{run:?}");
    assert_eq!(String::from_utf8_lossy(&run.stdout).trim(), "42");
}
