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

#[test]
fn overlay_session_reuses_exact_snapshots_and_recovers_after_a_bad_inner_frame() {
    let root = temp_dir::reserve("dur-project-overlay-session");
    let entry = root.join("main.dur");
    let provider = root.join("values.dur");
    let saved = b"module app scoped;import values;int main(){return values.answer();}";
    let stable_provider = b"module values;pub int answer(){return 42;}";
    fs::write(&entry, saved).unwrap();
    fs::write(&provider, stable_provider).unwrap();
    let unsaved_entry = b"module app scoped;import values;int main(){return values.answer(42);}";
    let good = frame(&[
        ("main.dur", unsaved_entry),
        ("values.dur", b"module values;pub int answer(int n){return n;}"),
    ]);
    let rejected = frame(&[
        ("main.dur", unsaved_entry),
        ("values.dur", b"module values;pub int answer(int n){return false;}"),
    ]);
    let invalid = b"DUR-OVERLAY-1\nvalues.dur\t00\ninvalid trailing bytes";
    let mut request = b"check\n".to_vec();
    for payload in [&good[..], &good, &rejected, invalid, &good] {
        writeln!(&mut request, "overlay {}", payload.len()).unwrap();
        request.extend_from_slice(payload);
    }
    request.extend_from_slice(b"check\r\n");
    let mut child = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["check-session"])
        .arg(&entry)
        .env("PATH", root.join("no-tools"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(&request).unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(output.status.success() && output.stderr.is_empty(), "{output:?}");
    let stdout = String::from_utf8(output.stdout).unwrap();
    let lines: Vec<_> = stdout.lines().collect();
    assert_eq!(lines.len(), 7, "{stdout}");
    for (line, hits, misses, ok) in [
        (lines[0], 0, 2, true), (lines[1], 0, 2, true), (lines[2], 2, 0, true),
        (lines[3], 1, 1, false), (lines[4], 0, 0, false), (lines[5], 0, 2, true),
        (lines[6], 0, 2, true),
    ] {
        assert!(line.contains(&format!(r#""hits":{hits},"misses":{misses}"#)), "{line}");
        assert!(line.contains(&format!(r#""ok":{ok}"#)), "{line}");
    }
    assert!(lines[3].contains("type mismatch in return"));
    assert!(lines[4].contains("overlay byte length must be canonical"));
    assert_eq!(fs::read(&entry).unwrap(), saved);
    assert_eq!(fs::read(&provider).unwrap(), stable_provider);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn overlay_session_refuses_oversized_or_truncated_outer_frames() {
    let root = temp_dir::reserve("dur-project-overlay-session-frame-limit");
    let entry = root.join("main.dur");
    fs::write(&entry, b"int main(){return 42;}").unwrap();
    for (input, message) in [
        ("overlay 9999999\n", "overlay frame byte limit"),
        ("overlay 015\nDUR-OVERLAY-1\n", "canonical overlay frame length"),
        ("overlay 50\nDUR-OVERLAY-1\n", "truncated overlay frame"),
    ] {
        let mut child = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("check-session")
            .arg(&entry)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        child.stdin.take().unwrap().write_all(input.as_bytes()).unwrap();
        let result = child.wait_with_output().unwrap();
        assert_eq!(result.status.code(), Some(1), "{result:?}");
        assert!(result.stdout.is_empty(), "{result:?}");
        assert!(String::from_utf8_lossy(&result.stderr).contains(message), "{result:?}");
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn identical_session_buffers_cannot_reuse_a_revoked_locked_import() {
    let root = temp_dir::reserve("dur-project-overlay-session-policy");
    let entry = root.join("main.dur");
    let vendor = root.join("vendor/provider");
    fs::create_dir_all(&vendor).unwrap();
    let provider = vendor.join("api.dur");
    let saved = b"module app scoped;int main(){return false;}";
    let saved_provider = b"module vendor.provider.api;pub int answer(){return 0;}";
    fs::write(&entry, saved).unwrap();
    fs::write(&provider, saved_provider).unwrap();
    let policy = root.join("dur.imports.v1");
    let allowed = b"DUR-IMPORTS-1\napp\napp provider\nprovider\n";
    fs::write(&policy, allowed).unwrap();
    let buffers = frame(&[
        ("main.dur",
         b"module app scoped;import vendor.provider.api;int main(){return vendor.provider.api.answer();}"),
        ("vendor/provider/api.dur",
         b"module vendor.provider.api;pub int answer(){return 42;}"),
    ]);
    let mut session = durc::next::CheckSession::default();
    let first = session.check_project_overlays_json(&entry, buffers.as_slice());
    assert!(first.0.1);
    let unchanged = session.check_project_overlays_json(&entry, buffers.as_slice());
    assert_eq!(unchanged.0, first.0);
    assert_eq!(unchanged.1.hits, 2);
    assert_eq!(unchanged.1.misses, 0);

    fs::write(&policy, b"DUR-IMPORTS-1\napp\napp relay\nprovider\nrelay provider\n").unwrap();
    let denied = session.check_project_overlays_json(&entry, buffers.as_slice());
    assert!(!denied.0.1 && denied.0.0.contains("locked import requires a direct dependency"), "{denied:?}");
    assert_eq!(
        denied.0,
        durc::next::check_project_overlays_json(&entry, buffers.as_slice()),
    );
    fs::write(&policy, allowed).unwrap();
    assert_eq!(session.check_project_overlays_json(&entry, buffers.as_slice()).0, first.0);
    assert_eq!(fs::read(&entry).unwrap(), saved);
    assert_eq!(fs::read(&provider).unwrap(), saved_provider);
    fs::remove_dir_all(root).unwrap();
}
