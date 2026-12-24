#![forbid(unsafe_code)]
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};
static SEQ: AtomicU64 = AtomicU64::new(0);
const GEN: &str = env!("CARGO_BIN_EXE_dur-genesis");
const DUR: &str = env!("CARGO_BIN_EXE_dur");
struct Project(PathBuf);
impl Project {
    fn new(multi: bool) -> Self {
        let path = std::env::temp_dir().join(format!(
            "genesis-doc-{}-{}",
            std::process::id(),
            SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        let p = Self(path);
        p.write(
            "dur.project",
            &format!(
                "DURPROJECT {}\nname doc-test\nversion 1.2.3\nprofile typed\nentry main.dur\n{}",
                if multi { 3 } else { 2 },
                if multi { "module lib.dur\n" } else { "" }
            ),
        );
        p.write("main.dur", "int main() { return 1 / 0; }");
        if multi {
            p.write(
                "lib.dur",
                "bool active(int n, bool ready) { return ready; }",
            );
        }
        p
    }
    fn write(&self, n: &str, text: &str) {
        fs::write(self.0.join(n), text).unwrap()
    }
    fn call(&self, bin: &str, op: &str) -> Output {
        Command::new(bin)
            .args(["typed", "project", op])
            .arg(&self.0)
            .output()
            .unwrap()
    }
    fn lock(&self) {
        let o = self.call(GEN, "lock");
        assert!(o.status.success(), "{:?}", o);
    }
    fn snapshot(&self) -> Vec<(PathBuf, Vec<u8>)> {
        let mut v = fs::read_dir(&self.0)
            .unwrap()
            .map(|e| {
                let p = e.unwrap().path();
                (p.clone(), fs::read(p).unwrap())
            })
            .collect::<Vec<_>>();
        v.sort();
        v
    }
    fn reject(&self) {
        let before = self.snapshot();
        let o = self.call(GEN, "doc");
        assert!(
            !o.status.success() && o.stdout.is_empty() && !o.stderr.is_empty(),
            "{:?}",
            o
        );
        assert_eq!(self.snapshot(), before);
    }
}
impl Drop for Project {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
#[test]
fn exact_document_both_entrypoints_and_manifest_versions_without_execution() {
    for multi in [false, true] {
        let p = Project::new(multi);
        p.write("unlisted.dur", "not code");
        p.lock();
        let before = p.snapshot();
        let sha = format!(
            "{:x}",
            Sha256::digest(fs::read(p.0.join("dur.lock")).unwrap())
        );
        let expected=format!("# doc-test 1.2.3\n\nTyped DPM function reference (DURPROJECT {}).\n\nLock SHA-256: `{}`\n\n## Sources\n\n- `main.dur`\n{}\n## Lowered functions\n\nConcrete IR signatures, including generated helpers when present.\n\n{}- `main() -> i64`\n", if multi {3} else {2},sha,if multi {"- `lib.dur`\n"}else{""},if multi {"- `active(n: i64, ready: bool) -> bool`\n"}else{""});
        for bin in [GEN, DUR] {
            let o = p.call(bin, "doc");
            assert!(o.status.success(), "{:?}", o);
            assert_eq!(o.stdout, expected.as_bytes());
            assert!(o.stderr.is_empty());
        }
        assert_eq!(before, p.snapshot());
    }
}
#[test]
fn reject_missing_modified_lock_changed_entry_or_auxiliary_no_writes() {
    let p = Project::new(true);
    p.reject();
    p.lock();
    let lock = fs::read(p.0.join("dur.lock")).unwrap();
    p.write("dur.lock", "wrong");
    p.reject();
    fs::write(p.0.join("dur.lock"), lock).unwrap();
    p.write("main.dur", "int main(){return 8;}");
    p.reject();
    p.write("main.dur", "int main() { return 1 / 0; }");
    p.write(
        "lib.dur",
        "bool active(int n, bool ready) { return false; }",
    );
    p.reject();
}
