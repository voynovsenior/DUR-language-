#![forbid(unsafe_code)]

use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{self, Command},
    sync::atomic::{AtomicU64, Ordering},
};

struct Work(PathBuf);
impl Work {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = env::temp_dir().join(format!(
                "dur-batch-test-{}-{}",
                process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
                Err(e) => panic!("create test directory: {e}"),
            }
        }
    }

    fn source(&self, name: &str, body: &str) -> PathBuf {
        let path = self.0.join(format!("{name}.dur"));
        fs::write(&path, body).unwrap();
        path
    }

    fn binary(&self, name: &str) -> PathBuf {
        self.0.join(format!("{name}{}", env::consts::EXE_SUFFIX))
    }
}
impl Drop for Work {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn batch() -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    command.arg("build-batch");
    command
}

fn result(path: &Path) -> String {
    let out = Command::new(path).output().unwrap();
    assert!(out.status.success(), "{out:?}");
    assert!(out.stderr.is_empty(), "{out:?}");
    String::from_utf8_lossy(&out.stdout).trim_end().to_owned()
}

#[test]
fn build_batch_publishes_distinct_hosted_and_direct_artifacts() {
    let work = Work::new();
    let a = work.source("hello", "int main(){return text_scalar_count(\"é\")+41;}");
    let b = work.source("length", "int main(){return text_len(\"🙂\")+3;}");
    let c = work.source("pure", "int main(){return 21;}");
    let output = [work.binary("a"), work.binary("b"), work.binary("c")];
    let compiled = batch()
        .args([&a, &output[0], &b, &output[1], &c, &output[2]])
        .env("CARGO_NET_OFFLINE", "true")
        .output()
        .unwrap();
    assert!(compiled.status.success(), "{compiled:?}");
    assert_eq!(
        output.iter().map(|p| result(p)).collect::<Vec<_>>(),
        ["42", "7", "21"]
    );
}

#[test]
fn batch_preflight_rejects_repeated_or_occupied_paths_before_compiling() {
    let work = Work::new();
    let a = work.source("first", "int main(){return 42;}");
    let b = work.source("second", "int main(){return 7;}");
    let output = work.binary("a");
    let existing = work.binary("existing");
    fs::write(&existing, b"preserve").unwrap();
    let occupied = batch().args([&a, &output, &b, &existing]).output().unwrap();
    assert_eq!(occupied.status.code(), Some(1), "{occupied:?}");
    assert!(!output.exists());
    assert_eq!(fs::read(&existing).unwrap(), b"preserve");
    let alias = work.0.join(".").join(output.file_name().unwrap());
    let duplicate = batch().args([&a, &output, &b, &alias]).output().unwrap();
    assert_eq!(duplicate.status.code(), Some(1), "{duplicate:?}");
    assert!(String::from_utf8_lossy(&duplicate.stderr).contains("output path repeated"));
    assert!(!output.exists());
}

#[test]
fn later_source_failure_never_publishes_that_output_or_runs_later_items() {
    let work = Work::new();
    let good = work.source("good", "int main(){return 42;}");
    let bad = work.source("bad", "int main(){return false;}");
    let outputs = [
        work.binary("good-output"),
        work.binary("bad-output"),
        work.binary("last-output"),
    ];
    let built = batch()
        .args([&good, &outputs[0], &bad, &outputs[1], &good, &outputs[2]])
        .output()
        .unwrap();
    assert_eq!(built.status.code(), Some(1), "{built:?}");
    assert!(String::from_utf8_lossy(&built.stderr).contains("build-batch item 2"));
    assert_eq!(result(&outputs[0]), "42");
    assert!(!outputs[1].exists());
    assert!(!outputs[2].exists());
}
