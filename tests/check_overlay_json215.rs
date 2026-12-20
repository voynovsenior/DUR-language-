#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::io::Write;
use std::path::Path;
use std::process::{Command, Output, Stdio};

fn check(entry: &Path, empty_path: &Path, text: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("check-overlay-json")
        .arg(entry)
        .env("PATH", empty_path)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(text).unwrap();
    child.wait_with_output().unwrap()
}

fn rejected(result: Output, diagnostic: &str, message: &str) -> String {
    assert_eq!(result.status.code(), Some(1), "{result:?}");
    assert!(result.stderr.is_empty(), "{result:?}");
    let out = String::from_utf8(result.stdout).unwrap();
    assert!(out.contains(diagnostic), "{out}");
    assert!(out.contains(message), "{out}");
    out
}

#[test]
fn overlay_preserves_local_module_resolution_and_byte_offsets_without_saving() {
    let root = temp_dir::reserve("dur-entry-overlay");
    let empty_path = root.join("no-toolchain");
    fs::create_dir(&empty_path).unwrap();
    let entry = root.join("entry.dur");
    let dependency = root.join("provider.dur");
    let saved = b"module app scoped; int main(){return false;}\n";
    let provider = b"module provider; pub int answer(){return 42;} int hidden(){return 0;}\n";
    fs::write(&entry, saved).unwrap();
    fs::write(&dependency, provider).unwrap();
    assert!(!durc::next::check_json_file(&entry).1);
    let valid = b"module app scoped; import provider; int main(){return provider.answer();}";
    let passed = check(&entry, &empty_path, valid);
    assert!(passed.status.success() && passed.stderr.is_empty(), "{passed:?}");
    assert_eq!(
        String::from_utf8(passed.stdout).unwrap().trim(),
        r#"{"ok":true,"diagnostic":null}"#
    );

    let bad = "/* 🦀 */ int main(){mut int v=42;mut ref int hold=mut ref v;return v+*hold;}";
    let diag = rejected(
        check(&entry, &empty_path, bad.as_bytes()),
        "DUR-E-OWNERSHIP",
        "entry.dur",
    );
    let pos = bad.find("v+*hold").unwrap();
    assert!(diag.contains(&format!(r#""start":{pos},"end":{}"#, pos + 1)), "{diag}");
    assert!(diag.contains("\"related\""), "{diag}");

    rejected(check(&entry, &empty_path, b"//\xff"), "DUR-E-LOAD", "byte 2: invalid UTF-8");
    rejected(
        check(&entry, &empty_path, &vec![b' '; 65_537]),
        "DUR-E-LOAD",
        "source byte limit (65536)",
    );
    let mut max = valid.to_vec();
    max.resize(65_536, b' ');
    assert!(check(&entry, &empty_path, &max).status.success());
    rejected(
        check(&root.join("missing.dur"), &empty_path, valid),
        "DUR-E-LOAD",
        "missing.dur",
    );
    let private = b"module app scoped; import provider; int main(){return provider.hidden();}";
    let (diagnostic, ok) = durc::next::check_json_overlay(&entry, &private[..]);
    assert!(!ok && diagnostic.contains("private"), "{diagnostic}");
    let vendored = root.join("vendor/provider");
    fs::create_dir_all(&vendored).unwrap();
    fs::write(vendored.join("api.dur"), b"module vendor.provider.api; pub int answer(){return 42;}").unwrap();
    let locked = b"module app scoped; import vendor.provider.api; int main(){return vendor.provider.api.answer();}";
    fs::write(root.join("dur.imports.v1"), b"DUR-IMPORTS-1\napp\napp relay\nprovider\nrelay provider\n").unwrap();
    rejected(
        check(&entry, &empty_path, locked),
        "DUR-E-LOAD",
        "locked import requires a direct dependency: app -> provider",
    );
    fs::write(root.join("dur.imports.v1"), b"DUR-IMPORTS-1\napp\napp provider\nprovider\n").unwrap();
    assert!(check(&entry, &empty_path, locked).status.success());
    assert_eq!(fs::read(&entry).unwrap(), saved);
    assert_eq!(fs::read(&dependency).unwrap(), provider);
    fs::remove_dir_all(root).unwrap();
}

#[cfg(unix)]
#[test]
fn overlay_entry_does_not_skip_the_regular_path_policy() {
    use std::os::unix::fs::symlink;
    let root = temp_dir::reserve("dur-entry-overlay-path");
    let real = root.join("real.dur");
    let linked = root.join("link.dur");
    fs::write(&real, b"int main(){return 42;}").unwrap();
    symlink(&real, &linked).unwrap();
    let (diagnostic, ok) = durc::next::check_json_overlay(&linked, b"int main(){return 42;}".as_slice());
    assert!(!ok && diagnostic.contains("symlinks and reparse points"), "{diagnostic}");
    fs::remove_dir_all(root).unwrap();
}
