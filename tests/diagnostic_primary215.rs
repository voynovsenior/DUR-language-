#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::io::Write;
use std::process::{Command, Stdio};

#[test]
fn unresolved_names_have_project_relative_original_utf8_ranges() {
    let dir = temp_dir::reserve("dur-primary-type-range");
    let entry = dir.join("main.dur");
    let library = dir.join("values.dur");
    fs::write(&entry, b"import values; int main(){return answer();}").unwrap();
    let bad = "module values;\r\n/* café 🦀 */ int answer(){return missing;}";
    fs::write(&library, bad).unwrap();
    let start = bad.find("missing").unwrap();
    let (report, ok) = durc::next::check_json_file(&entry);
    assert!(
        !ok && report.contains("\"code\":\"DUR-E-TYPE\""),
        "{report}"
    );
    assert!(
        report.contains(&format!(
            r#""primary":{{"file":"values.dur","start":{start},"end":{}}}"#,
            start + 7
        )),
        "{report}"
    );
    assert!(!report.contains("\"related\"") && !report.contains(&*dir.to_string_lossy()));

    fs::write(&library, "module values;int answer(){return 42;}").unwrap();
    let unsaved = "/* 😃 */ int main(){return absent;}";
    let start = unsaved.find("absent").unwrap();
    let empty = dir.join("no-toolchain");
    fs::create_dir(&empty).unwrap();
    let mut child = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("check-overlay-json")
        .arg(&entry)
        .env("PATH", &empty)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(unsaved.as_bytes())
        .unwrap();
    let out = child.wait_with_output().unwrap();
    assert_eq!(out.status.code(), Some(1), "{out:?}");
    assert!(out.stderr.is_empty(), "{out:?}");
    let overlay = String::from_utf8(out.stdout).unwrap();
    assert!(
        overlay.contains(&format!(
            r#""primary":{{"file":"main.dur","start":{start},"end":{}}}"#,
            start + 6
        )),
        "{overlay}"
    );
    assert!(
        durc::next::check_json_file(&entry).1,
        "saved source not preserved"
    );

    fs::write(&entry, "int main(){return false;}").unwrap();
    let (report, ok) = durc::next::check_json_file(&entry);
    assert!(!ok && !report.contains("\"primary\""), "{report}");
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn invalid_projections_and_immutable_writes_show_their_original_expression() {
    let dir = temp_dir::reserve("dur-type-field-ranges");
    let file = dir.join("main.dur");
    for (source, spelling, reason) in [
        (
            "/* 🦀 */ struct Inner{int value;}struct Outer{Inner child;}int main(){Outer p=Outer{child:Inner{value:42}};return p.child.missing;}",
            "p.child.missing",
            "unknown field Inner.missing",
        ),
        (
            "/* é */ int main(){int not_mutable=0;not_mutable=42;return not_mutable;}",
            "not_mutable=42",
            "assignment to immutable binding",
        ),
    ] {
        fs::write(&file, source).unwrap();
        let (report, good) = durc::next::check_json_file(&file);
        let start = source.find(spelling).unwrap();
        let length = spelling.split('=').next().unwrap().len();
        assert!(!good && report.contains(reason), "{report}");
        assert!(
            report.contains(&format!(
                r#""primary":{{"file":"main.dur","start":{start},"end":{}}}"#,
                start + length
            )),
            "{report}"
        );
    }
    fs::remove_dir_all(dir).unwrap();
}

fn load_span(report: &(String, bool), file: &str, start: usize, end: usize) {
    assert!(
        !report.1 && report.0.contains(r#""code":"DUR-E-LOAD""#),
        "{report:?}"
    );
    assert!(
        report.0.contains(&format!(
            r#""primary":{{"file":"{file}","start":{start},"end":{end}}}"#,
        )),
        "{report:?}"
    );
    assert!(!report.0.contains("\"related\""), "{report:?}");
}

#[test]
fn syntax_locations_survive_import_context_batch_session_and_overlay() {
    let dir = temp_dir::reserve("dur-primary-syntax-range");
    let main = dir.join("main.dur");
    let product = "import lib.bridge; int main(){return 42;}";
    fs::write(&main, product).unwrap();
    let lib = dir.join("lib");
    fs::create_dir(&lib).unwrap();
    fs::write(
        lib.join("bridge.dur"),
        "module lib.bridge; import lib.leaf;",
    )
    .unwrap();
    let source = "module /* café */ lib.leaf;\r\nint leaf(){return 😃;}";
    let leaf = lib.join("leaf.dur");
    fs::write(&leaf, source).unwrap();
    let at = source.find('😃').unwrap();
    let direct = durc::next::check_json_file(&main);
    load_span(&direct, "lib/leaf.dur", at, at + 4);
    assert!(direct.0.contains("import lib.bridge") && direct.0.contains("import lib.leaf"));
    assert_eq!(durc::next::check_deterministic_json_file(&main), direct);
    assert_eq!(
        durc::next::check_json_overlay(&main, product.as_bytes()),
        direct
    );
    let mut session = durc::next::CheckSession::default();
    assert_eq!(session.check_json(&main).0, direct);
    let (warm, cache) = session.check_json(&main);
    assert_eq!(warm, direct);
    assert!(cache.hits > 0);

    let batch = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("check-batch-json")
        .arg(&main)
        .arg(&main)
        .output()
        .unwrap();
    assert_eq!(batch.status.code(), Some(1));
    assert!(batch.stderr.is_empty());
    assert_eq!(
        String::from_utf8(batch.stdout)
            .unwrap()
            .matches(&direct.0)
            .count(),
        2
    );

    let header = "module lib./* café */ 😄;";
    fs::write(&leaf, header).unwrap();
    let at = header.find('😄').unwrap();
    load_span(&session.check_json(&main).0, "lib/leaf.dur", at, at + 4);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn syntax_locations_support_overlay_eof_and_leave_non_text_errors_unlocated() {
    let dir = temp_dir::reserve("dur-primary-syntax-eof");
    let file = dir.join("main.dur");
    let saved = "int main(){return 42;}";
    fs::write(&file, saved).unwrap();
    let missing_brace = "/* 🦀 */ int main(){return 42;";
    load_span(
        &durc::next::check_json_overlay(&file, missing_brace.as_bytes()),
        "main.dur",
        missing_brace.len(),
        missing_brace.len(),
    );
    let punctuation = "/* 🦀 */ int main(){return (;);}";
    let at = punctuation.find(';').unwrap();
    load_span(
        &durc::next::check_json_overlay(&file, punctuation.as_bytes()),
        "main.dur",
        at,
        at + 1,
    );
    assert_eq!(fs::read_to_string(&file).unwrap(), saved);
    for input in [
        b"//\xff".as_slice(),
        b"import missing; int main(){return 0;}",
    ] {
        let rejected = durc::next::check_json_overlay(&file, input);
        assert!(
            !rejected.1 && !rejected.0.contains("\"primary\""),
            "{rejected:?}"
        );
    }
    fs::remove_dir_all(dir).unwrap();
}
