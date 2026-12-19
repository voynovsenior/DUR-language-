#![forbid(unsafe_code)]

use durc::next::{CheckSession, check_json_file};
use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::time::{SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let age = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path =
            std::env::temp_dir().join(format!("dur-check-cache-{}-{age}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn incremental_syntax_matches_fresh_check_on_every_import_revision() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let left = dir.0.join("one.dur");
    let right = dir.0.join("two.dur");
    let mut session = CheckSession::default();
    let active = "module app scoped;import one;import two;int main(){return one.get()+two.get();}";
    fs::write(&main, active).unwrap();
    fs::write(&left, "module one;pub int get(){return 40;}").unwrap();
    fs::write(&right, "module two;pub int get(){return 2;}").unwrap();
    for (revision, hits, misses, files, good) in [
        ("initial", 0, 3, 3, true),
        ("warm", 3, 0, 3, true),
        ("body", 2, 1, 3, true),
        ("signature", 2, 1, 3, false),
        ("broken", 1, 1, 1, false),
        ("restored", 1, 2, 3, true),
        ("removed edge", 1, 1, 2, true),
        ("unchanged subset", 2, 0, 2, true),
    ] {
        match revision {
            "body" => fs::write(&left, "module one;pub int get(){return 41;}").unwrap(),
            "signature" => fs::write(&left, "module one;pub bool get(){return true;}").unwrap(),
            "broken" => fs::write(&left, "module one;pub int get(").unwrap(),
            "restored" => fs::write(&left, "module one;pub int get(){return 40;}").unwrap(),
            "removed edge" => {
                fs::write(
                    &main,
                    "module app scoped;import one;int main(){return one.get();}",
                )
                .unwrap();
                fs::remove_file(&right).unwrap();
            }
            _ => {}
        }
        let (actual, stats) = session.check_json(&main);
        assert_eq!(actual, check_json_file(&main), "{revision}");
        assert_eq!(actual.1, good, "{revision}: {actual:?}");
        assert_eq!(
            (stats.hits, stats.misses, stats.retained_files),
            (hits, misses, files),
            "{revision}: {stats:?}"
        );
        assert!(stats.retained_source_bytes <= 1_048_576, "{stats:?}");
    }
    // Same name and same source in a different project cannot reuse this
    // session's cache. Scope/link information is not global state.
    let other = Temp::new();
    let other_main = other.0.join("main.dur");
    fs::write(&other_main, "int main(){return 42;}").unwrap();
    let (fresh, stats) = session.check_json(&other_main);
    assert!(fresh.1);
    assert_eq!((stats.hits, stats.misses, stats.retained_files), (0, 1, 1));
}

#[test]
fn real_check_session_replies_on_each_line_without_a_toolchain() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let dep = dir.0.join("helper.dur");
    fs::write(&main, "import helper;int main(){return read();}").unwrap();
    fs::write(&dep, "module helper;int read(){return 42;}").unwrap();
    let mut child = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .env("PATH", dir.0.join("no-tools"))
        .arg("check-session")
        .arg(&main)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut input = child.stdin.take().unwrap();
    let mut output = BufReader::new(child.stdout.take().unwrap());
    for (revision, expected) in [(0, true), (1, true), (2, false), (3, true)] {
        match revision {
            2 => fs::write(&dep, "module helper;bool read(){return true;}").unwrap(),
            3 => fs::write(&dep, "module helper;int read(){return 42;}").unwrap(),
            _ => {}
        }
        input
            .write_all(if revision == 1 {
                b"check\r\n"
            } else {
                b"check\n"
            })
            .unwrap();
        input.flush().unwrap();
        let mut line = String::new();
        assert!(output.read_line(&mut line).unwrap() > 0);
        let fresh = check_json_file(&main);
        assert_eq!(fresh.1, expected);
        assert!(
            line.trim_end()
                .ends_with(&format!(",\"report\":{}}}", fresh.0)),
            "{line}"
        );
        assert!(
            line.contains(match revision {
                0 => "\"hits\":0",
                1 => "\"hits\":2",
                _ => "\"hits\":1",
            }),
            "{line}"
        );
    }
    drop(input);
    assert!(child.wait().unwrap().success());
}

#[test]
fn unchanged_ast_does_not_authorize_an_import_removed_from_the_manifest() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let policy = dir.0.join("dur.imports.v1");
    let dependency = dir.0.join("vendor/dep");
    fs::create_dir_all(&dependency).unwrap();
    fs::write(
        &main,
        "module app scoped;import vendor.dep.math;int main(){return vendor.dep.math.answer();}",
    )
    .unwrap();
    fs::write(
        dependency.join("math.dur"),
        "module vendor.dep.math;pub int answer(){return 42;}",
    )
    .unwrap();
    let mut session = CheckSession::default();
    let allow = "DUR-IMPORTS-1\nroot\ndep\nroot dep\n";
    for (revision, expected, hits) in [
        (allow, true, 0),
        (allow, true, 2),
        ("DUR-IMPORTS-1\nroot\nroot\n", false, 1),
        (allow, true, 1),
    ] {
        fs::write(&policy, revision).unwrap();
        let (reply, stats) = session.check_json(&main);
        assert_eq!(reply, check_json_file(&main));
        assert_eq!(reply.1, expected, "{reply:?}");
        assert_eq!(stats.hits, hits, "{stats:?}");
    }
}
