#![forbid(unsafe_code)]
use durc::next::genesis_project::command;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};
static UID: AtomicU64 = AtomicU64::new(0);

struct Project(PathBuf);
impl Project {
    fn new(source: &str) -> Self {
        let base = std::env::temp_dir().join(format!(
            "genesis-suite-{}-{}",
            std::process::id(),
            UID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&base).unwrap();
        let root = base.join("suite");
        command(&["new", root.to_str().unwrap()]).unwrap();
        fs::write(root.join("main.dur"), source).unwrap();
        command(&["project", "lock", root.to_str().unwrap()]).unwrap();
        Self(base)
    }
    fn root(&self) -> PathBuf {
        self.0.join("suite")
    }
    fn run(&self, dur: bool, alias: bool) -> Output {
        let mut cmd = Command::new(if dur {
            env!("CARGO_BIN_EXE_dur")
        } else {
            env!("CARGO_BIN_EXE_dur-genesis")
        });
        if !alias {
            cmd.arg("project");
        }
        cmd.arg("test").arg(self.root()).output().unwrap()
    }
}
impl Drop for Project {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn stdout(r: &Output) -> String {
    String::from_utf8(r.stdout.clone()).unwrap()
}
fn contents(root: &Path) -> Vec<(String, Vec<u8>)> {
    let mut files = fs::read_dir(root)
        .unwrap()
        .map(|e| {
            let e = e.unwrap();
            (
                e.file_name().into_string().unwrap(),
                fs::read(e.path()).unwrap(),
            )
        })
        .collect::<Vec<_>>();
    files.sort();
    files
}

#[test]
fn all_passes_deterministic_aliases_and_no_mutation() {
    let p=Project::new("int test_z(){return 0;} int test_a(){return 1-1;} int not_test(){return 9;} int main(){return 1;} int test_(){return 0;}");
    let before = contents(&p.root());
    let a = p.run(false, false);
    assert!(a.status.success(), "{a:?}");
    let report = stdout(&a);
    assert!(report.contains(r#""status":"passed","total":3,"passed":3,"failed":0"#));
    assert!(report.contains(r#""fuel_used":5,"tests":[{"name":"test_","status":"passed""#));
    assert!(report.find(r#""name":"test_""#) < report.find(r#""name":"test_a""#));
    assert!(report.find(r#""name":"test_a""#) < report.find(r#""name":"test_z""#));
    assert!(!report.contains("not_test"));
    for (dur, alias) in [(true, false), (true, true), (false, true), (false, false)] {
        let run = p.run(dur, alias);
        assert!(run.status.success(), "{run:?}");
        assert_eq!(a.stdout, run.stdout);
        assert!(run.stderr.is_empty());
    }
    assert_eq!(before, contents(&p.root()));
}

#[test]
fn complete_failure_report_nonzero_exit_and_traps() {
    let p=Project::new("int test_z(){return 0;} int test_e(){return 1/0;} int test_c(){return 9223372036854775807+1;} int test_b(){return -3;} int test_a(){return 0;} int test_d(){return 0>>64;} int main(){return 0;}");
    let before = contents(&p.root());
    let a = p.run(false, false);
    assert!(!a.status.success(), "{a:?}");
    let report = stdout(&a);
    assert!(report.contains(r#""status":"failed","total":6,"passed":2,"failed":4"#));
    assert!(
        report.contains(r#""name":"test_b","status":"failed","outcome":"returned","value":"-3""#)
    );
    for (name, kind) in [
        ("test_c", "overflow"),
        ("test_d", "invalid_shift"),
        ("test_e", "division_by_zero"),
    ] {
        assert!(report.contains(&format!(
            r#""name":"{name}","status":"failed","outcome":"trapped","trap":{{"kind":"{kind}""#
        )));
    }
    assert!(report.contains(r#""name":"test_z","status":"passed""#));
    let b = p.run(true, true);
    assert!(!b.status.success());
    assert_eq!(b.stdout, a.stdout);
    assert_eq!(before, contents(&p.root()));
}

#[test]
fn empty_suite_invalid_signatures_and_test_limit_fail_before_execution() {
    for source in [
        "int main(){return 0;}",
        "int test_bad(int x){return x;} int test_ok(){return 0;} int main(){return 0;}",
    ] {
        let p = Project::new(source);
        let r = p.run(false, false);
        assert!(!r.status.success(), "{r:?}");
        assert!(r.stdout.is_empty(), "{r:?}");
    }
    for n in [32, 33] {
        let mut source = String::from("int main(){return 0;}");
        for i in 0..n {
            source.push_str(&format!("int test_{i:02}(){{return 0;}}"));
        }
        let p = Project::new(&source);
        let r = p.run(false, false);
        assert_eq!(r.status.success(), n == 32);
        if n == 32 {
            assert!(stdout(&r).contains(r#""total":32,"passed":32,"failed":0"#));
        } else {
            assert!(r.stdout.is_empty());
        }
    }
}

#[test]
fn stale_lock_and_output_options_refused() {
    let p = Project::new("int test_ok(){return 0;} int main(){return 0;}");
    let out = p.0.join("report.json");
    let r = Command::new(env!("CARGO_BIN_EXE_dur-genesis"))
        .arg("project")
        .arg("test")
        .arg(p.root())
        .arg("--out")
        .arg(&out)
        .output()
        .unwrap();
    assert!(!r.status.success());
    assert!(!out.exists());
    fs::write(
        p.root().join("main.dur"),
        "int test_ok(){return 1;} int main(){return 0;}",
    )
    .unwrap();
    let before = contents(&p.root());
    let r = p.run(false, false);
    assert!(!r.status.success());
    assert!(r.stdout.is_empty());
    assert!(String::from_utf8_lossy(&r.stderr).contains("lock mismatch"));
    assert_eq!(before, contents(&p.root()));
}
