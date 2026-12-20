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
