#![forbid(unsafe_code)]
use durc::next::genesis_project::typed_command;
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};
static NEXT: AtomicU64 = AtomicU64::new(0);
struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let p = std::env::temp_dir().join(format!(
            "dur-project-morph-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn p(path: &Path) -> &str {
    path.to_str().unwrap()
}
fn prepare(root: &Path) -> String {
    fs::create_dir(root).unwrap();
    fs::write(
        root.join("dur.project"),
        "DURPROJECT 3\nname morph\nversion 1.2.3\nprofile typed\nentry main.dur\nmodule lib.dur\n",
    )
    .unwrap();
    fs::write(root.join("main.dur"), "int main(){if(id::<bool>(true)){return id::<int>(42);}else{return 0;}}\n").unwrap();
    fs::write(root.join("lib.dur"), "T id<T>(T a){return a;}\n").unwrap();
    typed_command(&["project", "lock", p(root)]).unwrap();
    typed_command(&["project", "build", p(root)]).unwrap();
    format!(
        "{:x}",
        Sha256::digest(fs::read(root.join("dur.lock")).unwrap())
    )
}
fn convert(root: &Path, target: &str, pin: &str, dest: &Path) -> Result<String, String> {
    typed_command(&[
        "project",
        "convert",
        p(root),
        "--to",
        target,
        "--lock-sha256",
        pin,
        "--into",
        p(dest),
    ])
}
#[test]
fn partitions_units_and_preserves_exact_sidecars() {
    let t = Temp::new();
    let root = t.0.join("src");
    let pin = prepare(&root);
    for target in ["c", "rust"] {
        let dest = t.0.join(target);
        let report = convert(&root, target, &pin, &dest).unwrap();
        assert_eq!(
            report.as_bytes(),
            fs::read(dest.join("morph.json")).unwrap()
        );
        assert_eq!(
            fs::read(dest.join("source.durir")).unwrap(),
            fs::read(root.join("project.durir")).unwrap()
        );
        assert_eq!(
            fs::read(dest.join("source.dur.lock")).unwrap(),
            fs::read(root.join("dur.lock")).unwrap()
        );
        assert!(
            report.contains("\"executed\":false")
                && report.contains("\"proof\":false")
                && report.contains("\"source\":null")
                && report.contains("\"virtual_start\":")
                && report.contains("\"terminal_span\":")
        );
        let ext = if target == "c" { "c" } else { "rs" };
        assert!(dest.join(format!("unit_00_main.{ext}")).is_file());
        assert!(dest.join(format!("unit_01_lib.{ext}")).is_file());
        assert!(dest.join(format!("unit_generated.{ext}")).is_file());
        assert!(dest
            .join(if target == "c" {
                "Makefile"
            } else {
                "Cargo.toml"
            })
            .is_file());
        let other = t.0.join(format!("{target}-repeat"));
        assert_eq!(convert(&root, target, &pin, &other).unwrap(), report);
        for f in fs::read_dir(&dest).unwrap() {
            let f = f.unwrap();
            assert_eq!(
                fs::read(f.path()).unwrap(),
                fs::read(other.join(f.file_name())).unwrap()
            );
        }
    }
}
#[test]
fn rejects_modified_or_unpinned_input_and_existing_target() {
    let t = Temp::new();
    let root = t.0.join("src");
    let pin = prepare(&root);
    let missing = t.0.join("missing");
    assert!(convert(&root, "rust", &"0".repeat(64), &missing).is_err());
    assert!(!missing.exists());
    let existing = t.0.join("exists");
    fs::create_dir(&existing).unwrap();
    fs::write(existing.join("keep"), b"safe").unwrap();
    assert!(convert(&root, "c", &pin, &existing).is_err());
    assert_eq!(fs::read(existing.join("keep")).unwrap(), b"safe");
    let f = root.join("lib.dur");
    let original = fs::read(&f).unwrap();
    fs::write(&f, b"T id<T>(T a){return a;}\n// changed\n").unwrap();
    assert!(convert(&root, "c", &pin, &missing).is_err() && !missing.exists());
    fs::write(&f, original).unwrap();
    fs::remove_file(root.join("project.durir")).unwrap();
    assert!(convert(&root, "rust", &pin, &missing).is_err() && !missing.exists());
}
