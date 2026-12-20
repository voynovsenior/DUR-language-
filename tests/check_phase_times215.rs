#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::process::Command;

#[test]
fn phase_observations_preserve_the_exact_report_and_mark_unreached_phases() {
    let path = temp_dir::reserve("dur-check-phases");
    let empty = path.join("no-toolchain");
    fs::create_dir(&empty).unwrap();
    let source = path.join("main.dur");

    for (text, type_reached, ownership_reached) in [
        ("int main(){return @;}", false, false),
        ("int main(){return false;}", true, false),
        (
            "int main(){mut int x=42;mut ref int hold=mut ref x;return x+*hold;}",
            true,
            true,
        ),
        ("int main(){return 42;}", true, true),
    ] {
        fs::write(&source, text).unwrap();
        let out = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("check-metrics-json")
            .arg(&source)
            .env("PATH", &empty)
            .output()
            .unwrap();
        let (ordinary, accepted) = durc::next::check_json_file(&source);
        assert_eq!(out.status.code(), Some(i32::from(!accepted)), "{out:?}");
        assert!(out.stderr.is_empty(), "{out:?}");
        let stdout = String::from_utf8(out.stdout).unwrap();
        let (header, report) = stdout
            .trim_end()
            .strip_prefix(r#"{"schema":1,"timings":{"load_ns":"#)
            .unwrap()
            .split_once(r#"},"report":"#)
            .unwrap();
        let (load, phases) = header.split_once(r#","type_ns":"#).unwrap();
        let (typed, ownership) = phases.split_once(r#","ownership_ns":"#).unwrap();
        assert!(load.parse::<u128>().is_ok());
        assert_eq!(typed.parse::<u128>().is_ok(), type_reached);
        assert_eq!(ownership.parse::<u128>().is_ok(), ownership_reached);
        if !type_reached {
            assert_eq!(typed, "null");
        }
        if !ownership_reached {
            assert_eq!(ownership, "null");
        }
        assert_eq!(report.strip_suffix('}').unwrap(), ordinary);
    }
    fs::remove_dir_all(path).unwrap();
}
