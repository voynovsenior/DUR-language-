#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::io::Write;
use std::path::Path;
use std::process::{Command, Output, Stdio};

fn frame(cases: &[(&str, &[u8])]) -> Vec<u8> {
    let mut bytes = b"DUR-OVERLAY-1\n".to_vec();
    for (name, source) in cases {
        writeln!(&mut bytes, "{name}\t{}", source.len()).unwrap();
        bytes.extend_from_slice(source);
    }
    bytes
}

fn cli(entry: &Path, input: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["check-project-overlay-json"])
        .arg(entry)
        .env("PATH", entry.parent().unwrap().join("no-tools"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(input).unwrap();
    child.wait_with_output().unwrap()
}

#[test]
fn multi_source_overlay_checks_the_same_graph_without_saving_or_reading_unreachable_files() {
    let root = temp_dir::reserve("dur-project-overlays");
    let entry = root.join("main.dur");
    let provider = root.join("values.dur");
    let saved = b"module app scoped;int main(){return false;}";
    let text = b"module values;pub int answer(){return 42;}";
    fs::write(&entry, saved).unwrap();
    fs::write(&provider, text).unwrap();
    let unsaved_entry = b"module app scoped;import values;int main(){return values.answer(42);}";
    let unsaved_provider = "module values;\r\n/* 🦀 */ pub int answer(int n){return n;}";
    let overlay = frame(&[
        ("main.dur", unsaved_entry),
        ("values.dur", unsaved_provider.as_bytes()),
        ("not-reachable.dur", b"this is not parsed or opened"),
    ]);
    let result = cli(&entry, &overlay);
    assert!(result.status.success() && result.stderr.is_empty(), "{result:?}");
    assert_eq!(result.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
    assert!(!root.join("not-reachable.dur").exists());

    let broken = unsaved_provider.replace("return n;", "return (false);");
    let (report, good) = durc::next::check_project_overlays_json(
        &entry,
        frame(&[("main.dur", unsaved_entry), ("values.dur", broken.as_bytes())]).as_slice(),
    );
    let start = broken.find("(false)").unwrap();
    assert!(
        !good && report.contains(&format!(
            r#""primary":{{"file":"values.dur","start":{start},"end":{}}}"#,
            start + "(false)".len(),
        )),
        "{report}"
    );

    let nested = b"module app scoped;import vendor.provider.api;int main(){return vendor.provider.api.answer();}";
    fs::create_dir_all(root.join("vendor/provider")).unwrap();
    fs::write(
        root.join("vendor/provider/api.dur"),
        "module vendor.provider.api;pub int answer(){return 0;}",
    )
    .unwrap();
    fs::write(root.join("dur.imports.v1"), "DUR-IMPORTS-1\napp\napp relay\nprovider\nrelay provider\n").unwrap();
    let locked = frame(&[
        ("main.dur", nested),
        ("vendor/provider/api.dur", b"module vendor.provider.api;pub int answer(){return 42;}"),
    ]);
    let (report, good) = durc::next::check_project_overlays_json(&entry, locked.as_slice());
    assert!(!good && report.contains("locked import requires a direct dependency"), "{report}");
    assert_eq!(fs::read(&entry).unwrap(), saved);
    assert_eq!(fs::read(&provider).unwrap(), text);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn project_overlay_frames_fail_closed_without_changing_the_legacy_entry_check() {
    let root = temp_dir::reserve("dur-project-overlay-frames");
    let entry = root.join("main.dur");
    let good = b"int main(){return 42;}";
    fs::write(&entry, good).unwrap();
    let over_count = (0..17).map(|id| format!("unused{id}.dur")).collect::<Vec<_>>();
    let records = over_count.iter().map(|name| (name.as_str(), &b""[..])).collect::<Vec<_>>();
    for (bytes, message) in [
        (b"other framing\n".to_vec(), "expected DUR-OVERLAY-1 header"),
        (frame(&[("../outside.dur", good)]), "safe relative"),
        (frame(&[("a//b.dur", good)]), "safe relative"),
        (frame(&[("C:path.dur", good)]), "safe relative"),
        (frame(&[("a\\b.dur", good)]), "safe relative"),
        (frame(&[("main.dur", good), ("main.dur", good)]), "duplicate overlay path"),
        (b"DUR-OVERLAY-1\nmain.dur\t00\n".to_vec(), "canonical decimal"),
        (b"DUR-OVERLAY-1\nmain.dur\t65537\n".to_vec(), "source byte limit"),
        (b"DUR-OVERLAY-1\nmain.dur\t7\nxx".to_vec(), "reading overlay body"),
        (frame(&[("main.dur", b"//\xff")]), "byte 2: invalid UTF-8"),
        (frame(&records), "buffer count limit"),
    ] {
        let (report, ok) = durc::next::check_project_overlays_json(&entry, bytes.as_slice());
        assert!(!ok && report.contains("DUR-E-LOAD") && report.contains(message), "{report}");
    }
    let exactly_count = frame(&records[..16]);
    assert!(durc::next::check_project_overlays_json(&entry, exactly_count.as_slice()).1);
    let value = vec![b' '; 65_536];
    let input = frame(&[("unused.dur", value.as_slice())]);
    assert!(durc::next::check_project_overlays_json(&entry, input.as_slice()).1);
    assert!(durc::next::check_json_overlay(&entry, good.as_slice()).1);
    fs::remove_dir_all(root).unwrap();
}

#[cfg(unix)]
#[test]
fn reachable_overlay_cannot_replace_a_nonregular_or_redirected_source() {
    let root = temp_dir::reserve("dur-project-overlay-path");
    let entry = root.join("main.dur");
    fs::write(&entry, b"import remote;int main(){return answer();}").unwrap();
    let text = b"int answer(){return 42;}";
    let real = root.join("saved.dur");
    fs::write(&real, text).unwrap();
    let target = root.join("remote.dur");
    std::os::unix::fs::symlink(&real, &target).unwrap();
    let input = frame(&[("remote.dur", text)]);
    let (report, ok) = durc::next::check_project_overlays_json(&entry, input.as_slice());
    assert!(!ok && report.contains("symlinks and reparse points"), "{report}");
    fs::remove_file(&target).unwrap();
    fs::create_dir(&target).unwrap();
    let (report, ok) = durc::next::check_project_overlays_json(&entry, input.as_slice());
    assert!(!ok && report.contains("expected a regular source file"), "{report}");
    fs::remove_dir_all(root).unwrap();
}
