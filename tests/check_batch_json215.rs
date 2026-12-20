#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use std::fs;
use std::process::Command;

#[test]
fn checks_every_requested_entry_in_order_without_host_tools() {
    let protocol = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("--protocol-json").output().unwrap();
    assert!(protocol.status.success() && protocol.stderr.is_empty());
    assert!(String::from_utf8_lossy(&protocol.stdout).contains("\"check_batch_json\":1"));
    let dir = temp_dir::reserve("dur-batch-check");
    let empty_path = dir.join("no-toolchain");
    fs::create_dir(&empty_path).unwrap();
    let files = [dir.join("type.dur"), dir.join("ok.dur"), dir.join("load.dur")];
    for (path, text) in files.iter().zip([
        "int main(){return false;}",
        "int main(){return 42;}",
        "int main(){return @;}",
    ]) {
        fs::write(path, text).unwrap();
    }
    let invoke = |args: &[std::path::PathBuf]| {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("check-batch-json")
            .args(args)
            .env("PATH", &empty_path)
            .output()
            .unwrap()
    };
    let written = invoke(&files);
    assert_eq!(written.status.code(), Some(1), "{written:?}");
    assert!(written.stderr.is_empty(), "{written:?}");
    let payload = String::from_utf8(written.stdout).unwrap().replace("\r\n", "\n");
    let reports = files
        .iter()
        .map(|path| durc::next::check_json_file(path).0)
        .collect::<Vec<_>>()
        .join(",");
    assert_eq!(payload, format!("{{\"schema\":1,\"ok\":false,\"reports\":[{reports}]}}\n"));
    assert!(payload.find("DUR-E-TYPE").unwrap() < payload.find("DUR-E-LOAD").unwrap());

    let passed = invoke(&[files[1].clone(), files[1].clone()]);
    assert!(passed.status.success() && passed.stderr.is_empty(), "{passed:?}");
    let text = String::from_utf8(passed.stdout).unwrap();
    assert!(text.starts_with("{\"schema\":1,\"ok\":true,"));

    for count in [0, 33] {
        let rejected = invoke(&vec![dir.join("unread-file.dur"); count]);
        assert_eq!(rejected.status.code(), Some(1), "{rejected:?}");
        assert!(rejected.stdout.is_empty(), "{rejected:?}");
        assert!(String::from_utf8_lossy(&rejected.stderr).contains("requires 1..=32 entry files"));
    }
    fs::remove_dir_all(dir).unwrap();
}
