#![forbid(unsafe_code)]
use durc::next::genesis_project::command;
use sha2::{Digest, Sha256};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
static UID: AtomicU64 = AtomicU64::new(0);

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "genesis-dpm-test-{}-{}",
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
fn path(p: &Path) -> &str {
    p.to_str().unwrap()
}
fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

#[test]
fn full_locked_lifecycle_and_exact_hashes() {
    let tmp = Temp::new();
    let dir = tmp.0.join("my-project");
    let arg = path(&dir);
    assert_eq!(
        command(&["new", arg]).unwrap(),
        "Created project my-project\n"
    );
    let manifest = fs::read(dir.join("dur.project")).unwrap();
    let source = fs::read(dir.join("main.dur")).unwrap();
    assert_eq!(
        manifest,
        b"DURPROJECT 1\nname my-project\nversion 0.1.0\nentry main.dur\n"
    );
    assert_eq!(source, b"int main() { return 42; }\n");
    assert!(!dir.join("dur.lock").exists());
    for operation in ["check", "build", "run"] {
        assert!(command(&["project", operation, arg]).is_err());
    }
    assert_eq!(
        command(&["project", "lock", arg]).unwrap(),
        "Locked project my-project\n"
    );
    assert!(command(&["project", "check", arg])
        .unwrap()
        .contains("DURIR 1 i64-checked"));
    assert_eq!(
        command(&["project", "build", arg]).unwrap(),
        "Built project.durir\n"
    );
    let ir = fs::read(dir.join("project.durir")).unwrap();
    let lock = fs::read_to_string(dir.join("dur.lock")).unwrap();
    assert_eq!(
        lock,
        format!(
            "DURLOCK 1\nmanifest {}\nsource {}\nir {}\n",
            digest(&manifest),
            digest(&source),
            digest(&ir)
        )
    );
    assert!(command(&["project", "run", arg])
        .unwrap()
        .contains(r#""value":"42""#));
    assert!(command(&["new", arg]).is_err());
    assert!(command(&["project", "lock", arg]).is_err());
    assert!(command(&["project", "build", arg]).is_err());
    assert_eq!(fs::read(dir.join("project.durir")).unwrap(), ir);
    assert_eq!(fs::read_to_string(dir.join("dur.lock")).unwrap(), lock);
    assert_eq!(fs::read_dir(&dir).unwrap().count(), 4);
}

#[test]
fn lock_mismatch_and_ir_admission_fail_closed() {
    let tmp = Temp::new();
    let dir = tmp.0.join("app");
    let arg = path(&dir);
    command(&["new", arg]).unwrap();
    command(&["project", "lock", arg]).unwrap();
    for changed in [
        b"int main(){return 43;}\n".as_slice(),
        b"int main(){return true;}\n",
    ] {
        fs::write(dir.join("main.dur"), changed).unwrap();
        for operation in ["check", "build", "run"] {
            assert!(command(&["project", operation, arg]).is_err());
        }
        assert!(!dir.join("project.durir").exists());
    }
    fs::write(dir.join("main.dur"), b"int main(){return ~3;}\n").unwrap();
    fs::rename(dir.join("dur.lock"), dir.join("previous.lock")).unwrap();
    command(&["project", "lock", arg]).unwrap();
    assert!(command(&["project", "check", arg])
        .unwrap()
        .contains("DURIR 6"));
    assert!(command(&["project", "run", arg])
        .unwrap()
        .contains(r#""value":"-4""#));
    let before = fs::read(dir.join("dur.lock")).unwrap();
    fs::write(
        dir.join("dur.project"),
        b"DURPROJECT 1\nname app\nversion 0.1.1\nentry main.dur\n",
    )
    .unwrap();
    assert!(command(&["project", "run", arg]).is_err());
    assert_eq!(fs::read(dir.join("dur.lock")).unwrap(), before);
}

#[test]
fn reject_paths_noncanonical_manifest_and_existing_data() {
    let tmp = Temp::new();
    let dir = tmp.0.join("sample");
    let arg = path(&dir);
    fs::create_dir(&dir).unwrap();
    fs::write(dir.join("keep"), b"untouched").unwrap();
    assert!(command(&["new", arg]).is_err());
    assert_eq!(fs::read(dir.join("keep")).unwrap(), b"untouched");
    assert!(command(&["new", path(&tmp.0.join("UPPER"))]).is_err());
    assert!(command(&["new", path(&tmp.0.join("con"))]).is_err());
    assert!(command(&["new", path(&tmp.0.join("com0"))]).is_err());
    assert!(command(&["new", path(&tmp.0.join("lpt0"))]).is_err());
    assert!(command(&["project", "lock", path(&dir.join("../sample"))]).is_err());
    for content in [
        "DURPROJECT 2\nname sample\nversion 0.1.0\nentry main.dur\n",
        "DURPROJECT 1\nname sample\nversion 00.1.0\nentry main.dur\n",
        "DURPROJECT 1\nname sample\nversion 0.1.0\nentry ../main.dur\n",
        "DURPROJECT 1\nname sample\nversion 0.1.0\nentry con.dur\n",
        "DURPROJECT 1\nname sample\nversion 0.1.0\nentry main.dur",
        "DURPROJECT 1\r\nname sample\r\nversion 0.1.0\r\nentry main.dur\r\n",
        "DURPROJECT 1\nname sample\nversion 0.1.0\nentry main.dur\ndependency other\n",
    ] {
        fs::write(dir.join("dur.project"), content).unwrap();
        assert!(command(&["project", "lock", arg]).is_err(), "{content}");
        assert!(!dir.join("dur.lock").exists());
    }
    assert!(command(&["project", "run", arg, "--out", "bad"]).is_err());
}

#[cfg(unix)]
#[test]
fn refuses_symlinks_in_inputs_and_outputs() {
    use std::os::unix::fs::symlink;
    let tmp = Temp::new();
    let dir = tmp.0.join("project");
    let arg = path(&dir);
    command(&["new", arg]).unwrap();
    let outside = tmp.0.join("outside.dur");
    fs::write(&outside, b"int main(){return 7;}\n").unwrap();
    fs::remove_file(dir.join("main.dur")).unwrap();
    symlink(&outside, dir.join("main.dur")).unwrap();
    assert!(command(&["project", "lock", arg]).is_err());
    fs::remove_file(dir.join("main.dur")).unwrap();
    fs::write(dir.join("main.dur"), b"int main(){return 7;}\n").unwrap();
    command(&["project", "lock", arg]).unwrap();
    let link = tmp.0.join("alias");
    symlink(&dir, &link).unwrap();
    assert!(command(&["project", "check", path(&link)]).is_err());
    for tail in ["/", "/.", "//./"] {
        let spelling = format!("{}{tail}", link.display());
        assert!(
            command(&["project", "check", &spelling]).is_err(),
            "{spelling}"
        );
    }
    symlink(&outside, dir.join("project.durir")).unwrap();
    assert!(command(&["project", "build", arg]).is_err());
    assert_eq!(fs::read(outside).unwrap(), b"int main(){return 7;}\n");
    let lock = dir.join("dur.lock");
    let backup = tmp.0.join("lock.txt");
    fs::rename(&lock, &backup).unwrap();
    symlink(backup, lock).unwrap();
    assert!(command(&["project", "run", arg]).is_err());
}
