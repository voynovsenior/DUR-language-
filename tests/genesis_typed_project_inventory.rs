#![forbid(unsafe_code)]
use durc::next::genesis_project::typed_command;
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};
static UID: AtomicU64 = AtomicU64::new(0);
struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "genesis-inventory-{}-{}",
            std::process::id(),
            UID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
fn cmd(root: &Path, op: &str) -> Result<String, String> {
    typed_command(&["project", op, root.to_str().unwrap()])
}
fn inventory_expected(root: &Path, format: u8, files: &[&str]) -> String {
    let manifest = fs::read(root.join("dur.project")).unwrap();
    let lock = fs::read(root.join("dur.lock")).unwrap();
    let ir_sha = String::from_utf8_lossy(&lock)
        .lines()
        .last()
        .unwrap()
        .strip_prefix("ir ")
        .unwrap()
        .to_string();
    let rows = files
        .iter()
        .map(|name| {
            format!(
                r#"{{"file":"{name}","sha256":"{}"}}"#,
                sha(&fs::read(root.join(name)).unwrap())
            )
        })
        .collect::<Vec<_>>();
    format!(
        r#"{{"profile":"genesis-typed-project-inventory-v1","project":"test","version":"0.1.0","manifest_format":{format},"lock_verified":true,"manifest_sha256":"{}","ir_sha256":"{ir_sha}","lock_sha256":"{}","sources":[{}]}}"#,
        sha(&manifest),
        sha(&lock),
        rows.join(",")
    ) + "\n"
}
#[test]
fn exact_v2_readonly_inventory_and_missing_lock() {
    let t = Temp::new();
    let r = &t.0;
    fs::write(
        r.join("dur.project"),
        b"DURPROJECT 2\nname test\nversion 0.1.0\nprofile typed\nentry main.dur\n",
    )
    .unwrap();
    fs::write(r.join("main.dur"), b"int main(){return 42;}").unwrap();
    assert!(cmd(r, "inventory").is_err());
    assert!(!r.join("dur.lock").exists());
    cmd(r, "lock").unwrap();
    let lock = fs::read(r.join("dur.lock")).unwrap();
    assert_eq!(
        cmd(r, "inventory").unwrap(),
        inventory_expected(r, 2, &["main.dur"])
    );
    assert_eq!(cmd(r, "inventory").unwrap(), cmd(r, "inventory").unwrap());
    assert_eq!(fs::read(r.join("dur.lock")).unwrap(), lock);
    assert!(!r.join("project.durir").exists());
    fs::write(r.join("main.dur"), b"int main(){return 43;}").unwrap();
    assert!(cmd(r, "inventory").unwrap_err().contains("lock mismatch"));
    assert_eq!(fs::read(r.join("dur.lock")).unwrap(), lock);
}
#[test]
fn exact_v3_order_and_stale_auxiliary_refusal() {
    let t = Temp::new();
    let r = &t.0;
    fs::write(r.join("dur.project"),b"DURPROJECT 3\nname test\nversion 0.1.0\nprofile typed\nentry start.dur\nmodule a.dur\nmodule b.dur\n").unwrap();
    fs::write(r.join("start.dur"), b"int main(){ return first(); }").unwrap();
    fs::write(r.join("a.dur"), b"int first(){return second();}").unwrap();
    fs::write(r.join("b.dur"), b"int second(){return 42;}").unwrap();
    fs::write(r.join("unlisted.dur"), b"invalid").unwrap();
    cmd(r, "lock").unwrap();
    let lock = fs::read(r.join("dur.lock")).unwrap();
    let out = cmd(r, "inventory").unwrap();
    assert_eq!(
        out,
        inventory_expected(r, 3, &["start.dur", "a.dur", "b.dur"])
    );
    assert!(!out.contains("unlisted"));
    assert!(!r.join("project.durir").exists());
    fs::write(r.join("b.dur"), b"int second(){return 42;}\n").unwrap();
    assert!(cmd(r, "inventory").unwrap_err().contains("lock mismatch"));
    assert_eq!(fs::read(r.join("dur.lock")).unwrap(), lock);
}
