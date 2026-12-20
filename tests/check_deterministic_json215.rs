#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn separates_profile_rejections_from_ordinary_frontend_errors_without_host_tools() {
    let dir = temp_dir::reserve("dur-profile-json");
    let empty = dir.join("no-toolchain");
    fs::create_dir(&empty).unwrap();
    let file = dir.join("main.dur");
    let manifest = dir.join("dur.project");
    fs::write(
        &manifest,
        "name=profile_check\nversion=1.0.0\nentry=main.dur\n",
    )
    .unwrap();
    let direct = || {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("check-deterministic-json")
            .arg(&file)
            .env("PATH", &empty)
            .output()
            .unwrap()
    };
    let package = || {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .args(["package", "check-deterministic-json"])
            .arg(&dir)
            .env("PATH", &empty)
            .output()
            .unwrap()
    };

    for (source, code) in [
        ("int main(){const auto n=40+2;return n;}", None),
        ("int main(){return false;}", Some("DUR-E-TYPE")),
        ("int main(){return @;}", Some("DUR-E-LOAD")),
        (
            "struct Record{int value;}int main(){return 42;}",
            Some("DUR-E-PROFILE"),
        ),
        (
            "int main(){int[2] values=[20,22];return values[0]+values[1];}",
            Some("DUR-E-PROFILE"),
        ),
        (
            r#"int unused(){int wrote=print_text("never executed");return wrote;}int main(){return 42;}"#,
            Some("DUR-E-PROFILE"),
        ),
        (
            "int hidden(){float64 value=1.25;return 0;}int main(){return 42;}",
            Some("DUR-E-PROFILE"),
        ),
        (
            "int main(){mut int x=42;mut ref int hold=mut ref x;return x+*hold;}",
            Some("DUR-E-OWNERSHIP"),
        ),
    ] {
        fs::write(&file, source).unwrap();
        let actual = direct();
        let packaged = package();
        assert_eq!(
            actual.status.code(),
            Some(i32::from(code.is_some())),
            "{actual:?}"
        );
        assert_eq!(actual.status, packaged.status, "{packaged:?}");
        assert_eq!(actual.stdout, packaged.stdout, "{packaged:?}");
        assert!(
            actual.stderr.is_empty() && packaged.stderr.is_empty(),
            "{actual:?}"
        );
        let report = String::from_utf8(actual.stdout).unwrap();
        if let Some(code) = code {
            assert!(report.contains(&format!(r#""code":"{code}""#)), "{report}");
            if code == "DUR-E-PROFILE" {
                assert!(durc::next::check_json_file(&file).1, "{source}");
            }
        } else {
            assert_eq!(report.trim(), r#"{"ok":true,"diagnostic":null}"#);
        }
    }

    fs::write(&manifest, "name=broken\n").unwrap();
    let invalid = package();
    assert_eq!(invalid.status.code(), Some(1), "{invalid:?}");
    assert!(invalid.stderr.is_empty());
    assert!(String::from_utf8_lossy(&invalid.stdout).contains("DUR-E-PROJECT"));
    fs::remove_dir_all(dir).unwrap();
}
