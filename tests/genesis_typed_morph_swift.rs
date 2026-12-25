use std::{fs, process::Command};
#[test]
fn swift_export_contains_explicit_checked_boundary_and_no_import_alias() {
    let compiler = env!("CARGO_BIN_EXE_dur-genesis");
    let source = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("examples/genesis/typed_javascript_demo.dur");
    let output = Command::new(compiler)
        .arg("typed")
        .arg("convert")
        .arg(source)
        .args(["--to", "swift"])
        .output()
        .unwrap();
    assert!(output.status.success());
    let t = String::from_utf8(output.stdout).unwrap();
    for exact in [
        "public enum DurTrap: String, Error",
        "case overflow, division_by_zero, invalid_shift",
        "addingReportingOverflow",
        "subtractingReportingOverflow",
        "multipliedReportingOverflow",
        "Int64.min",
        "public func dur_fn_main() throws -> Int64",
        "try dur_fn_add",
        "#if !DUR_LIBRARY",
        "@main struct DurEntry",
        "let t2: Bool",
    ] {
        assert!(t.contains(exact), "{exact}");
    }
    let dir = std::env::temp_dir().join(format!("dur-swift-negative-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let target = dir.join("DurProgram.swift");
    let dest = dir.join("forbidden.dur");
    fs::write(&target, t).unwrap();
    let output = Command::new(compiler)
        .args(["typed", "import-source"])
        .arg(&target)
        .args(["--from", "swift", "--out"])
        .arg(&dest)
        .output()
        .unwrap();
    assert!(!output.status.success() && !dest.exists());
    fs::remove_dir_all(dir).unwrap();
}
